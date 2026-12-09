"""Read-only Federal Register collector for BIS (export control) documents.

Every BIS document published in the window is listed; keyword matches only
add a "possibly relevant" tag, so nothing is silently dropped. Document text
is untrusted input and is never interpreted beyond keyword matching.
"""

from __future__ import annotations

import json
import re
import urllib.parse
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from clever_trade.models import NewsItem, SourceResult
from clever_trade.sources import Fetch, _failure, http_get


API_URL = "https://www.federalregister.gov/api/v1/documents.json"
DOCUMENT_URL_PREFIX = "https://www.federalregister.gov/documents/"
BIS_AGENCY = "industry-and-security-bureau"
NEW_YORK = ZoneInfo("America/New_York")
PAGE_SIZE = 100

TYPE_LABELS = {
    "Rule": "正式规则（生效日期以原文为准）",
    "Proposed Rule": "拟议规则（尚未生效）",
    "Notice": "通知",
    "Presidential Document": "总统文件",
}

RELEVANCE_KEYWORDS = {
    "semiconductor": r"semiconductors?",
    "advanced computing": r"advanced computing",
    "integrated circuit": r"integrated circuits?",
    "artificial intelligence": r"artificial intelligence|\bAI\b",
    "model weights": r"model weights",
    "supercomputer": r"supercomput\w*",
    "data center": r"data ?cent(?:er|re)s?",
    "entity list": r"entity list",
    "China": r"\bChina\b|\bPRC\b|People's Republic of China|Chinese",
    "NVIDIA": r"NVIDIA",
    "chip": r"\bchips?\b",
}
_KEYWORDS = {name: re.compile(pattern, re.IGNORECASE) for name, pattern in RELEVANCE_KEYWORDS.items()}


def relevance_tags(text: str) -> tuple[str, ...]:
    return tuple(name for name, pattern in _KEYWORDS.items() if pattern.search(text))


def query_url(first_day: date, last_day: date) -> str:
    params = [
        ("conditions[agencies][]", BIS_AGENCY),
        ("conditions[publication_date][gte]", first_day.isoformat()),
        ("conditions[publication_date][lte]", last_day.isoformat()),
        ("order", "newest"),
        ("per_page", str(PAGE_SIZE)),
    ] + [("fields[]", field) for field in ("title", "type", "abstract", "html_url", "publication_date", "document_number")]
    return f"{API_URL}?{urllib.parse.urlencode(params)}"


def _clean(text: object, limit: int) -> str:
    return " ".join(text.split())[:limit] if isinstance(text, str) else ""


def collect_bis_documents(
    now: datetime, lookback_start: datetime, fetch: Fetch = http_get
) -> tuple[tuple[NewsItem, ...], SourceResult]:
    """Window is by Federal Register publication date (New York), which only has day precision."""
    source = "Federal Register (BIS)"
    first_day = lookback_start.astimezone(NEW_YORK).date()
    last_day = now.astimezone(NEW_YORK).date()
    try:
        payload = json.loads(fetch(query_url(first_day, last_day), {}, 3_000_000))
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
            matched = relevance_tags(f"{title} {_clean(entry.get('abstract'), 2000)}")
            tags = (str(doc_type) if doc_type in TYPE_LABELS else "Other", "publication date only")
            if matched:
                tags += ("possibly relevant",) + tuple(f"keyword:{name}" for name in matched)
            found[url] = NewsItem(
                title=f"BIS {label}：{title}",
                url=url,
                publisher="Federal Register",
                published_at=datetime.combine(published_day, time(0), NEW_YORK),
                fetched_at=now,
                evidence_status="official_publication",
                category="regulator",
                subject="BIS",
                tags=tags,
            )
        news = tuple(sorted(found.values(), key=lambda entry: entry.published_at, reverse=True))
        count = payload.get("count")
        window = f"publication dates {first_day.isoformat()}..{last_day.isoformat()}"
        if isinstance(count, int) and count > len(results):
            return news, SourceResult(source, "error", f"incomplete: {len(results)} of {count} document(s) returned; {window}", now)
        return news, SourceResult(source, "ok", f"checked; {len(news)} document(s); {window}", now)
    except (AttributeError, KeyError, ValueError, TypeError, OSError, TimeoutError) as exc:
        return (), SourceResult(source, "error", _failure(exc), now)
