"""Bounded, read-only collectors for company feeds and minute quotes."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from typing import TYPE_CHECKING

from defusedxml import ElementTree as SafeET  # rejects entity expansion, DTDs and external entities

from clever_trade.models import NewsItem, Quote, SourceResult

if TYPE_CHECKING:
    # Type annotation only; all parsing goes through defusedxml.
    from xml.etree.ElementTree import Element  # nosec B405


TWELVE_DATA_URL = "https://api.twelvedata.com/quote"
TWELVE_DATA_PUBLIC_URL = "https://twelvedata.com/docs"
Fetch = Callable[[str, Mapping[str, str], int], bytes]


class _HttpsOnlyRedirects(urllib.request.HTTPRedirectHandler):
    """Follow redirects only to https URLs (no downgrade to http, no other schemes)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).scheme != "https":
            raise ValueError("redirect to a non-https URL refused")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER = urllib.request.build_opener(_HttpsOnlyRedirects)


def http_get(url: str, headers: Mapping[str, str], max_bytes: int) -> bytes:
    """GET an https URL with a size limit. Other schemes (file:, http:, ...) are refused."""
    if urllib.parse.urlsplit(url).scheme != "https":
        raise ValueError("only https URLs are fetched")
    request = urllib.request.Request(url, headers={"User-Agent": "Clever-Trade/0.1", **headers})
    # The scheme is checked above and on every redirect.
    with _OPENER.open(request, timeout=10) as response:  # nosec B310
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


def _feed_entries(root: Element) -> list[tuple[str, str, datetime, bool]]:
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
        root = SafeET.fromstring(fetch(url, {}, 2_000_000))
        found: dict[str, NewsItem] = {}
        for title, link, stamp, is_update_time in _feed_entries(root):
            if not title or not link.startswith(link_prefix) or stamp.tzinfo is None:
                continue
            stamp = stamp.astimezone(timezone.utc)
            if not lookback_start <= stamp <= now:
                continue
            tags = ("feed updated time; first publication may be earlier",) if is_update_time else ()
            found[link] = NewsItem(
                title, link, publisher, stamp, now, "publisher_claim", "company_release", subject, tags,
                publication_time_kind="feed_updated" if is_update_time else "published",
            )
        news = tuple(sorted(found.values(), key=lambda entry: entry.published_at, reverse=True))
        return news, SourceResult(source, "ok", f"checked; {len(news)} item(s) in window", now)
    except (ValueError, TypeError, SafeET.ParseError, OSError, TimeoutError) as exc:
        return (), SourceResult(source, "error", _failure(exc), now)


STALE_AFTER = timedelta(minutes=20)


def _decimal(value: object) -> Decimal | None:
    if value in (None, ""):
        return None
    number = Decimal(str(value))
    if not number.is_finite() or number <= 0:
        raise ValueError("non-positive price")
    return number


def collect_twelve_data_quote(
    now: datetime, api_key: str | None, fetch: Fetch = http_get, symbol: str = "NVDA"
) -> tuple[Quote | None, SourceResult]:
    """Latest quote with previous close, open, day range and 52-week range (Twelve Data /quote)."""
    source = f"Twelve Data Basic ({symbol})"
    if not api_key:
        return None, SourceResult(source, "unavailable", "TWELVE_DATA_API_KEY not configured", now)
    url = f"{TWELVE_DATA_URL}?{urllib.parse.urlencode({'symbol': symbol, 'timezone': 'UTC'})}"
    try:
        payload = json.loads(fetch(url, {"Authorization": f"apikey {api_key}"}, 200_000))
        if not isinstance(payload, dict):
            raise ValueError("unexpected data")
        if payload.get("status") == "error":
            code = payload.get("code")
            detail = f"provider rejected request (code {code})" if isinstance(code, int) else "provider rejected request"
            return None, SourceResult(source, "error", detail, now)
        if payload.get("symbol") != symbol:
            raise ValueError("unexpected symbol")
        last_update = datetime.fromtimestamp(int(payload["last_quote_at"]), timezone.utc)
        if last_update - now > timedelta(minutes=1):
            raise ValueError("quote time in the future")
        is_open = payload.get("is_market_open") is True
        week = payload.get("fifty_two_week") if isinstance(payload.get("fifty_two_week"), dict) else {}
        flags = ["latest trade on partial free feed, not an executable quote"]
        if not is_open:
            flags.append("market closed: values are from the last session, not live")
        elif now - last_update > STALE_AFTER:
            minutes = int((now - last_update).total_seconds() // 60)
            flags.append(f"stale: last update {minutes} minutes before collection")
        raw_volume = payload.get("volume")
        exchange = payload.get("exchange") or "unknown exchange"
        quote = Quote(
            symbol=symbol,
            venue=f"US partial free feed; listed on {exchange}",
            currency=str(payload["currency"]),
            session="open" if is_open else "closed",
            source=source,
            source_url=TWELVE_DATA_PUBLIC_URL,
            last_update=last_update,
            fetched_at=now,
            price=_decimal(payload["close"]),
            previous_close=_decimal(payload.get("previous_close")),
            open=_decimal(payload.get("open")),
            day_high=_decimal(payload.get("high")),
            day_low=_decimal(payload.get("low")),
            week52_low=_decimal(week.get("low")),
            week52_high=_decimal(week.get("high")),
            volume=int(raw_volume) if raw_volume not in (None, "") else None,
            volume_scope="partial US venues (~5% of US volume per provider; NOT consolidated, not comparable to average volume)",
            quality_flags=tuple(flags),
        )
        detail = "latest quote; partial US venue coverage" + ("" if is_open else "; market closed")
        return quote, SourceResult(source, "ok", detail, now)
    except (AttributeError, IndexError, KeyError, ValueError, TypeError, InvalidOperation, OSError, TimeoutError, OverflowError) as exc:
        return None, SourceResult(source, "error", _failure(exc), now)
