"""Cross-run memory of items already sent by email, so later briefs can fold them.

Local JSON file for now; a cloud deployment can swap the storage while keeping the
same load/record contract. Items are keyed by their source URL.
"""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from pathlib import Path

from clever_trade.models import NewsItem, Report, require_aware


DEFAULT_STATE_PATH = Path(__file__).resolve().parent.parent / "data" / "state" / "seen.json"
RETENTION = timedelta(days=30)
VERSION = 1


@dataclass(frozen=True)
class SeenEntry:
    first_reported_at: datetime
    run_name: str


@dataclass(frozen=True)
class SeenState:
    entries: Mapping[str, SeenEntry] = field(default_factory=dict)
    available: bool = True
    problem: str = ""


def load_seen(path: Path = DEFAULT_STATE_PATH) -> SeenState:
    """A missing file is a normal first run. A broken file yields an empty, unavailable state."""
    if not path.exists():
        return SeenState()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or payload.get("version") != VERSION or not isinstance(payload.get("entries"), dict):
            raise ValueError("unexpected structure")
        entries = {}
        for url, raw in payload["entries"].items():
            reported = datetime.fromisoformat(raw["first_reported_at"])
            require_aware(reported)
            if not isinstance(url, str) or not url.startswith("https://") or not isinstance(raw.get("run"), str):
                raise ValueError("unexpected entry")
            entries[url] = SeenEntry(reported, raw["run"])
        return SeenState(entries)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return SeenState({}, False, "去重记录无法读取，本次全部按新条目处理")


def record_seen(
    path: Path, state: SeenState, urls: Iterable[str], run_name: str, now: datetime
) -> int:
    """Add urls not yet known, drop entries older than RETENTION, write atomically. Returns new count."""
    require_aware(now)
    entries = {url: entry for url, entry in state.entries.items() if now - entry.first_reported_at <= RETENTION}
    added = 0
    for url in urls:
        if url not in entries:
            entries[url] = SeenEntry(now, run_name)
            added += 1
    payload = {
        "version": VERSION,
        "entries": {
            url: {"first_reported_at": entry.first_reported_at.isoformat(), "run": entry.run_name}
            for url, entry in sorted(entries.items())
        },
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=".seen-", suffix=".json", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as target:
            json.dump(payload, target, ensure_ascii=False, indent=1)
            target.write("\n")
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    return added


def _mark(items: tuple[NewsItem, ...], state: SeenState) -> tuple[NewsItem, ...]:
    marked = []
    for item in items:
        entry = state.entries.get(item.url)
        marked.append(replace(item, previously_reported_at=entry.first_reported_at, previously_reported_run=entry.run_name) if entry else item)
    return tuple(marked)


def annotate_report(report: Report, state: SeenState) -> Report:
    """Flag items already sent in an earlier email; nothing is removed."""
    sections = tuple(
        replace(section, releases=_mark(section.releases, state), filings=_mark(section.filings, state))
        for section in report.sections
    )
    return replace(
        report, sections=sections, regulatory=_mark(report.regulatory, state),
        dedup_note="" if state.available else state.problem,
    )


def report_urls(report: Report) -> tuple[str, ...]:
    items = [item for section in report.sections for item in section.releases + section.filings]
    return tuple(item.url for item in items + list(report.regulatory))
