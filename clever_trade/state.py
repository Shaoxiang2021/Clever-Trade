"""Cross-run memory of items already sent by email, so later briefs can fold them.

Stored as one JSON document, either a local file or an S3 object (s3://bucket/key).
Items are keyed by their source URL. S3 writes are conditional, so two runs that
record at the same time merge instead of overwriting each other.
"""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Protocol

from clever_trade.models import NewsItem, Report, require_aware


DEFAULT_STATE_PATH = Path(__file__).resolve().parent.parent / "data" / "state" / "seen.json"
RETENTION = timedelta(days=30)
VERSION = 1


@dataclass(frozen=True)
class SeenEntry:
    first_reported_at: datetime
    run_name: str
    first_observed_at: datetime | None = None


@dataclass(frozen=True)
class SeenState:
    entries: Mapping[str, SeenEntry] = field(default_factory=dict)
    available: bool = True
    problem: str = ""
    token: str | None = None  # storage version the entries were read from (S3 ETag)


class StateConflict(Exception):
    """The stored document changed since it was read."""


class StateStore(Protocol):
    def read(self) -> tuple[bytes | None, str | None]: ...
    def write(self, data: bytes, token: str | None) -> None: ...


class LocalStore:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def __str__(self) -> str:
        return str(self.path)

    def read(self) -> tuple[bytes | None, str | None]:
        return (self.path.read_bytes(), None) if self.path.exists() else (None, None)

    def write(self, data: bytes, token: str | None) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle, temporary = tempfile.mkstemp(prefix=".seen-", suffix=".json", dir=self.path.parent)
        try:
            with os.fdopen(handle, "wb") as target:
                target.write(data)
            os.replace(temporary, self.path)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise


class S3Store:
    """One S3 object. Writes use If-Match / If-None-Match so concurrent writers cannot overwrite each other."""

    def __init__(self, bucket: str, key: str, client=None) -> None:
        if not bucket or not key:
            raise ValueError("S3 state location needs a bucket and a key")
        self.bucket, self.key = bucket, key
        self._client = client

    def __str__(self) -> str:
        return f"s3://{self.bucket}/{self.key}"

    @property
    def client(self):
        if self._client is None:
            import boto3  # available in the Lambda image; not needed for local runs

            self._client = boto3.client("s3")
        return self._client

    @staticmethod
    def _code(exc: Exception) -> str:
        return str(getattr(exc, "response", {}).get("Error", {}).get("Code", ""))

    def read(self) -> tuple[bytes | None, str | None]:
        try:
            response = self.client.get_object(Bucket=self.bucket, Key=self.key)
        except Exception as exc:
            if self._code(exc) in ("NoSuchKey", "404"):
                return None, None
            raise OSError(f"S3 read failed ({self._code(exc) or type(exc).__name__})") from None
        return response["Body"].read(), response["ETag"]

    def write(self, data: bytes, token: str | None) -> None:
        condition = {"IfMatch": token} if token else {"IfNoneMatch": "*"}
        try:
            self.client.put_object(Bucket=self.bucket, Key=self.key, Body=data, ContentType="application/json", **condition)
        except Exception as exc:
            if self._code(exc) in ("PreconditionFailed", "ConditionalRequestConflict", "412", "409"):
                raise StateConflict(str(self)) from None
            raise OSError(f"S3 write failed ({self._code(exc) or type(exc).__name__})") from None


def open_store(location: str | Path | StateStore) -> StateStore:
    """A path, an s3://bucket/key URI or an existing store."""
    if isinstance(location, (LocalStore, S3Store)):
        return location
    text = str(location)
    if text.startswith("s3://"):
        bucket, _, key = text[5:].partition("/")
        return S3Store(bucket, key)
    return LocalStore(Path(text))


def load_seen(location: str | Path | StateStore = DEFAULT_STATE_PATH) -> SeenState:
    """A missing document is a normal first run. A broken or unreadable one yields an empty, unavailable state."""
    token = None
    try:
        raw, token = open_store(location).read()
        if raw is None:
            return SeenState()
        payload = json.loads(raw.decode("utf-8"))
        if not isinstance(payload, dict) or payload.get("version") != VERSION or not isinstance(payload.get("entries"), dict):
            raise ValueError("unexpected structure")
        entries = {}
        for url, value in payload["entries"].items():
            reported = datetime.fromisoformat(value["first_reported_at"])
            require_aware(reported)
            if not isinstance(url, str) or not url.startswith("https://") or not isinstance(value.get("run"), str):
                raise ValueError("unexpected entry")
            observed_raw = value.get("first_observed_at")
            observed = datetime.fromisoformat(observed_raw) if observed_raw is not None else None
            if observed is not None:
                require_aware(observed)
            entries[url] = SeenEntry(reported, value["run"], observed)
        return SeenState(entries, token=token)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return SeenState({}, False, "去重记录无法读取，本次全部按新条目处理", token)


def _encode(entries: Mapping[str, SeenEntry]) -> bytes:
    payload = {
        "version": VERSION,
        "entries": {
            url: {
                "first_reported_at": entry.first_reported_at.isoformat(), "run": entry.run_name,
                "first_observed_at": entry.first_observed_at.isoformat() if entry.first_observed_at is not None else None,
            }
            for url, entry in sorted(entries.items())
        },
    }
    return (json.dumps(payload, ensure_ascii=False, indent=1) + "\n").encode("utf-8")


def record_seen(
    location: str | Path | StateStore, state: SeenState, urls: Iterable[str], run_name: str, now: datetime,
    attempts: int = 3, *, observations: Mapping[str, datetime] | None = None,
) -> int:
    """Add urls not yet known, drop entries older than RETENTION and write. Returns the new count.

    If another run wrote in between, re-read, merge and retry; after the last attempt
    StateConflict is raised (an OSError subclass is not used, so callers can tell them apart).
    """
    require_aware(now)
    store = open_store(location)
    urls = tuple(urls)
    observations = observations or {}
    for attempt in range(attempts):
        entries = {url: entry for url, entry in state.entries.items() if now - entry.first_reported_at <= RETENTION}
        added = 0
        for url in urls:
            if url not in entries:
                entries[url] = SeenEntry(now, run_name, observations.get(url))
                added += 1
            elif (entry := entries[url]).first_observed_at is not None and url in observations:
                entries[url] = replace(entry, first_observed_at=min(entry.first_observed_at, observations[url]))
        try:
            store.write(_encode(entries), state.token)
            return added
        except StateConflict:
            if attempt == attempts - 1:
                raise
            state = load_seen(store)
    raise AssertionError("unreachable")


def _mark(items: tuple[NewsItem, ...], state: SeenState) -> tuple[NewsItem, ...]:
    marked = []
    for item in items:
        entry = state.entries.get(item.url)
        if entry:
            marked.append(replace(item, previously_reported_at=entry.first_reported_at,
                                  previously_reported_run=entry.run_name, first_observed_at=entry.first_observed_at))
        else:
            marked.append(item)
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


def report_items(report: Report) -> tuple[NewsItem, ...]:
    items = [item for section in report.sections for item in section.releases + section.filings]
    return (*items, *report.regulatory)


def report_urls(report: Report) -> tuple[str, ...]:
    return tuple(item.url for item in report_items(report))
