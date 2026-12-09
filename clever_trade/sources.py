"""Bounded, read-only collectors for company feeds and minute quotes."""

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


ATOM = "{http://www.w3.org/2005/Atom}"


def _clean_title(text: str | None) -> str:
    return " ".join((text or "").split())[:500]


def _feed_entries(root: ET.Element) -> list[tuple[str, str, datetime, bool]]:
    """Return (title, link, timestamp, timestamp_is_update_time) for RSS 2.0 or Atom."""
    entries = []
    if root.tag == "rss":
        for item in root.findall("./channel/item"):
            published_raw = item.findtext("pubDate")
            if not published_raw:
                continue
            published = parsedate_to_datetime(published_raw)
            entries.append((_clean_title(item.findtext("title")), (item.findtext("link") or "").strip(), published, False))
    elif root.tag == f"{ATOM}feed":
        for entry in root.findall(f"{ATOM}entry"):
            link = next(
                (node.get("href", "") for node in entry.findall(f"{ATOM}link") if node.get("rel", "alternate") == "alternate"),
                "",
            ).strip()
            published_raw = entry.findtext(f"{ATOM}published")
            stamp_raw = published_raw or entry.findtext(f"{ATOM}updated")
            if not stamp_raw:
                continue
            stamp = datetime.fromisoformat(stamp_raw.strip())
            entries.append((_clean_title(entry.findtext(f"{ATOM}title")), link, stamp, published_raw is None))
    else:
        raise ValueError("unexpected feed type")
    return entries


def collect_feed(
    now: datetime,
    lookback_start: datetime,
    url: str,
    publisher: str,
    link_prefix: str,
    subject: str,
    fetch: Fetch = http_get,
) -> tuple[tuple[NewsItem, ...], SourceResult]:
    """Official company RSS/Atom headlines; only links under link_prefix are accepted."""
    source = f"{publisher} feed"
    try:
        root = ET.fromstring(fetch(url, {}, 2_000_000))
        found: dict[str, NewsItem] = {}
        for title, link, stamp, is_update_time in _feed_entries(root):
            if not title or not link.startswith(link_prefix) or stamp.tzinfo is None:
                continue
            stamp = stamp.astimezone(timezone.utc)
            if not lookback_start <= stamp <= now:
                continue
            tags = ("feed updated time; first publication may be earlier",) if is_update_time else ()
            found[link] = NewsItem(title, link, publisher, stamp, now, "publisher_claim", "company_release", subject, tags)
        news = tuple(sorted(found.values(), key=lambda entry: entry.published_at, reverse=True))
        return news, SourceResult(source, "ok", f"checked; {len(news)} item(s) in window", now)
    except (ValueError, TypeError, ET.ParseError, OSError, TimeoutError) as exc:
        return (), SourceResult(source, "error", _failure(exc), now)


def collect_nvidia_news(
    now: datetime, lookback_start: datetime, fetch: Fetch = http_get
) -> tuple[tuple[NewsItem, ...], SourceResult]:
    """Compatibility wrapper for the original single-symbol entry point."""
    news, status = collect_feed(
        now, lookback_start, RSS_URL, "NVIDIA Newsroom", "https://nvidianews.nvidia.com/", "NVDA", fetch,
    )
    return news, SourceResult("NVIDIA Newsroom RSS", status.status, status.detail, status.checked_at)


def collect_twelve_data_quote(
    now: datetime, api_key: str | None, fetch: Fetch = http_get, symbol: str = "NVDA"
) -> tuple[Quote | None, SourceResult]:
    source = f"Twelve Data Basic ({symbol})"
    if not api_key:
        return None, SourceResult(source, "unavailable", "TWELVE_DATA_API_KEY not configured", now)
    params = urllib.parse.urlencode({
        "symbol": symbol, "interval": "1min", "outputsize": "2", "timezone": "UTC"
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
        if meta.get("symbol") != symbol or meta.get("interval") != "1min":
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
            symbol=symbol,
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
