"""Bounded, read-only collectors for the first NVDA prototype."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

from clever_trade.models import NewsItem, Quote, SourceResult


RSS_URL = "https://nvidianews.nvidia.com/cats/press_release.xml"
TWELVE_DATA_URL = "https://api.twelvedata.com/time_series"
TWELVE_DATA_PUBLIC_URL = "https://twelvedata.com/docs"
Fetch = Callable[[str, Mapping[str, str], int], bytes]


def http_get(url: str, headers: Mapping[str, str], max_bytes: int) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "Clever-Trade/0.1", **headers})
    with urllib.request.urlopen(request, timeout=10) as response:
        data = response.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError("response exceeded size limit")
    return data


def _failure(exc: Exception) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        return f"HTTP {exc.code}"
    if isinstance(exc, (OSError, TimeoutError)):
        return "network error or timeout"
    return "invalid or oversized source data"


def collect_nvidia_news(
    now: datetime, lookback_start: datetime, fetch: Fetch = http_get
) -> tuple[tuple[NewsItem, ...], SourceResult]:
    try:
        raw = fetch(RSS_URL, {}, 2_000_000)
        root = ET.fromstring(raw)
        if root.tag != "rss":
            raise ValueError("unexpected feed type")
        found: dict[str, NewsItem] = {}
        for item in root.findall("./channel/item"):
            title = " ".join((item.findtext("title") or "").split())[:500]
            url = (item.findtext("link") or "").strip()
            published_raw = item.findtext("pubDate")
            if not title or not url.startswith("https://nvidianews.nvidia.com/") or not published_raw:
                continue
            published = parsedate_to_datetime(published_raw).astimezone(timezone.utc)
            if not lookback_start <= published <= now:
                continue
            found[url] = NewsItem(title, url, "NVIDIA Newsroom", published, now, "publisher_claim")
        news = tuple(sorted(found.values(), key=lambda entry: entry.published_at, reverse=True))
        return news, SourceResult("NVIDIA Newsroom RSS", "ok", f"checked; {len(news)} item(s) in window", now)
    except (ValueError, TypeError, ET.ParseError, OSError, TimeoutError) as exc:
        return (), SourceResult("NVIDIA Newsroom RSS", "error", _failure(exc), now)


def collect_twelve_data_quote(
    now: datetime, api_key: str | None, fetch: Fetch = http_get
) -> tuple[Quote | None, SourceResult]:
    source = "Twelve Data Basic"
    if not api_key:
        return None, SourceResult(source, "unavailable", "TWELVE_DATA_API_KEY not configured", now)
    params = urllib.parse.urlencode({
        "symbol": "NVDA", "interval": "1min", "outputsize": "2", "timezone": "UTC"
    })
    url = f"{TWELVE_DATA_URL}?{params}"
    try:
        raw = fetch(url, {"Authorization": f"apikey {api_key}"}, 200_000)
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            raise ValueError("unexpected data")
        if payload.get("status") == "error":
            code = payload.get("code")
            detail = f"provider rejected request (code {code})" if isinstance(code, int) else "provider rejected request"
            return None, SourceResult(source, "error", detail, now)
        meta = payload["meta"]
        if meta.get("symbol") != "NVDA" or meta.get("interval") != "1min":
            raise ValueError("unexpected symbol or interval")
        if not isinstance(payload.get("values"), list) or not payload["values"]:
            return None, SourceResult(source, "unavailable", "no minute bars returned", now)
        latest = max(payload["values"], key=lambda bar: bar["datetime"])
        bar_start = datetime.fromisoformat(latest["datetime"])
        bar_start = bar_start.replace(tzinfo=timezone.utc) if bar_start.tzinfo is None else bar_start.astimezone(timezone.utc)
        age = now - bar_start
        if age < timedelta(minutes=-1) or age > timedelta(minutes=20):
            return None, SourceResult(source, "unavailable", "latest minute bar is outside the 20-minute freshness window", now)
        price = Decimal(str(latest["close"]))
        raw_volume = latest.get("volume")
        volume = int(raw_volume) if raw_volume is not None else None
        local = bar_start.astimezone(ZoneInfo("America/New_York"))
        regular = local.weekday() < 5 and (9, 30) <= (local.hour, local.minute) < (16, 0)
        quote = Quote(
            symbol="NVDA",
            venue=f"US partial free feed; listed on {meta.get('exchange') or 'unknown exchange'}",
            currency=meta["currency"],
            session="regular" if regular else "unclassified",
            source=source,
            source_url=TWELVE_DATA_PUBLIC_URL,
            bar_start=bar_start,
            fetched_at=now,
            price=price,
            volume=volume,
            volume_scope="partial US venues (~5% of US volume per provider; NOT consolidated)",
            volume_interval="1 minute",
            quality_flags=("minute-bar close, not executable quote",),
        )
        return quote, SourceResult(source, "ok", "latest 1-minute bar; partial US venue coverage", now)
    except (AttributeError, IndexError, KeyError, ValueError, TypeError, InvalidOperation, OSError, TimeoutError) as exc:
        return None, SourceResult(source, "error", _failure(exc), now)
