"""Read-only Federal Register collector for BIS (export control) documents.

Every BIS document published in the window is listed; keyword matches only
add a "possibly relevant" tag, so nothing is silently dropped. Document text
is untrusted input and is never interpreted beyond keyword matching.
"""

from __future__ import annotations

import json
import re
import urllib.parse
from collections.abc import Mapping
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from clever_trade.models import DisclosureExcerpt, NewsItem, SourceResult
from clever_trade.sources import Fetch, _failure, http_get


API_URL = "https://www.federalregister.gov/api/v1/documents.json"
DOCUMENT_URL_PREFIX = "https://www.federalregister.gov/documents/"
BIS_AGENCY = "industry-and-security-bureau"
NEW_YORK = ZoneInfo("America/New_York")
PAGE_SIZE = 100
_DOCUMENT_NUMBER = re.compile(r"[A-Z0-9]{1,6}-[A-Z0-9-]{1,20}", re.IGNORECASE)

TYPE_LABELS = {
    "Rule": "正式规则（生效日期以原文为准）",
    "Proposed Rule": "拟议规则（尚未生效）",
    "Notice": "通知",
    "Presidential Document": "总统文件",
}

DEFAULT_KEYWORDS = (
    "semiconductor", "advanced computing", "integrated circuit", "artificial intelligence", "AI",
    "model weights", "supercomputer", "supercomputing", "data center", "datacenter",
    "entity list", "China", "PRC", "Chinese", "chip",
)


def _phrase(word: str) -> re.Pattern[str]:
    """Whole-word, case-insensitive match that also accepts a plain plural."""
    return re.compile(rf"(?<!\w){re.escape(word)}(?:s|es)?(?!\w)", re.IGNORECASE)


def relevance_tags(
    text: str,
    keywords: tuple[str, ...] = DEFAULT_KEYWORDS,
    symbol_keywords: Mapping[str, tuple[str, ...]] | None = None,
) -> tuple[str, ...]:
    tags = [f"keyword:{word}" for word in keywords if _phrase(word).search(text)]
    for symbol, words in (symbol_keywords or {}).items():
        if any(_phrase(word).search(text) for word in words):
            tags.append(f"mentions:{symbol}")
    return tuple(tags)


def query_url(first_day: date, last_day: date, agency: str = BIS_AGENCY) -> str:
    params = [
        ("conditions[agencies][]", agency),
        ("conditions[publication_date][gte]", first_day.isoformat()),
        ("conditions[publication_date][lte]", last_day.isoformat()),
        ("order", "newest"),
        ("per_page", str(PAGE_SIZE)),
    ] + [("fields[]", field) for field in (
        "title", "type", "abstract", "html_url", "publication_date", "document_number", "effective_on", "correction_of",
    )]
    return f"{API_URL}?{urllib.parse.urlencode(params)}"


def _clean(text: object, limit: int) -> str:
    return " ".join(text.split())[:limit] if isinstance(text, str) else ""


def collect_bis_documents(
    now: datetime,
    lookback_start: datetime,
    fetch: Fetch = http_get,
    agency: str = BIS_AGENCY,
    keywords: tuple[str, ...] = DEFAULT_KEYWORDS,
    symbol_keywords: Mapping[str, tuple[str, ...]] | None = None,
    name: str = "BIS",
) -> tuple[tuple[NewsItem, ...], SourceResult]:
    """Window is by Federal Register publication date (New York), which only has day precision."""
    source = f"Federal Register ({name})"
    first_day = lookback_start.astimezone(NEW_YORK).date()
    last_day = now.astimezone(NEW_YORK).date()
    try:
        payload = json.loads(fetch(query_url(first_day, last_day, agency), {}, 3_000_000))
        if not isinstance(payload, dict):
            raise ValueError("unexpected payload")
        results = payload.get("results", [])
        if not isinstance(results, list):
            raise ValueError("unexpected results")
        found: dict[str, NewsItem] = {}
        for entry in results:
            if not isinstance(entry, dict):
                continue
            url = entry.get("html_url")
            doc_type = entry.get("type")
            title = _clean(entry.get("title"), 300)
            if not isinstance(url, str) or not url.startswith(DOCUMENT_URL_PREFIX) or not title:
                continue
            published_day = date.fromisoformat(str(entry.get("publication_date")))
            if not first_day <= published_day <= last_day:
                continue
            label = TYPE_LABELS.get(doc_type, "其他类型文件")
            abstract = _clean(entry.get("abstract"), 2000)
            matched = relevance_tags(f"{title} {abstract}", keywords, symbol_keywords)
            number = _clean(entry.get("document_number"), 40)
            document_id = number if _DOCUMENT_NUMBER.fullmatch(number) else None
            effective_raw = entry.get("effective_on")
            try:
                effective_on = date.fromisoformat(effective_raw) if isinstance(effective_raw, str) and effective_raw else None
            except ValueError:
                effective_on = None
            excerpts = (DisclosureExcerpt(
                id=f"fr:{document_id or url}:abstract", url=url, document_id=document_id or url,
                locator="Federal Register → Abstract", text=abstract,
            ),) if abstract else ()
            tags = (str(doc_type) if doc_type in TYPE_LABELS else "Other", "publication date only")
            if matched:
                tags += ("possibly relevant",) + matched
            found[url] = NewsItem(
                title=f"{name} {label}：{title}",
                url=url,
                publisher="Federal Register",
                published_at=datetime.combine(published_day, time(0), NEW_YORK),
                fetched_at=now,
                evidence_status="official_publication",
                category="regulator",
                subject=name,
                tags=tags,
                document_id=document_id,
                publication_precision="date",
                amendment=bool(entry.get("correction_of")),
                effective_on=effective_on,
                excerpts=excerpts,
                body_status="excerpt" if excerpts else None,
                body_detail="官方摘要，具体条款以正文为准" if excerpts else "",
            )
        news = tuple(sorted(found.values(), key=lambda entry: entry.published_at, reverse=True))
        count = payload.get("count")
        window = f"publication dates {first_day.isoformat()}..{last_day.isoformat()}"
        if isinstance(count, int) and count > len(results):
            return news, SourceResult(source, "error", f"incomplete: {len(results)} of {count} document(s) returned; {window}", now)
        return news, SourceResult(source, "ok", f"checked; {len(news)} document(s); {window}", now)
    except (AttributeError, KeyError, ValueError, TypeError, OSError, TimeoutError) as exc:
        return (), SourceResult(source, "error", _failure(exc), now)
