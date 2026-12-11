"""Evidence-carrying records used by collectors and report renderers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Literal


def require_aware(value: datetime) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamps must include a timezone")


@dataclass(frozen=True)
class Quote:
    symbol: str
    venue: str
    currency: str
    session: str
    source: str
    source_url: str
    bar_start: datetime
    fetched_at: datetime
    price: Decimal
    volume: int | None
    volume_scope: str
    volume_interval: str
    quality_flags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        require_aware(self.bar_start)
        require_aware(self.fetched_at)
        if self.price <= 0:
            raise ValueError("price must be positive")
        if self.volume is not None and self.volume < 0:
            raise ValueError("volume cannot be negative")


@dataclass(frozen=True)
class NewsItem:
    title: str
    url: str
    publisher: str
    published_at: datetime
    fetched_at: datetime
    evidence_status: Literal["publisher_claim", "filing_metadata", "official_publication"]
    category: Literal["company_release", "sec_filing", "regulator"] = "company_release"
    subject: str = ""
    tags: tuple[str, ...] = ()
    previously_reported_at: datetime | None = None  # set when an earlier sent email already carried this item
    previously_reported_run: str = ""

    def __post_init__(self) -> None:
        require_aware(self.published_at)
        require_aware(self.fetched_at)
        if self.previously_reported_at is not None:
            require_aware(self.previously_reported_at)
        if not self.url.startswith("https://"):
            raise ValueError("news URL must be HTTPS")
        if not isinstance(self.tags, tuple):
            raise ValueError("tags must be a tuple")


@dataclass(frozen=True)
class SourceResult:
    source: str
    status: Literal["ok", "unavailable", "error"]
    detail: str
    checked_at: datetime

    def __post_init__(self) -> None:
        require_aware(self.checked_at)


@dataclass(frozen=True)
class Checkpoint:
    code: Literal["xetra_after_open", "us_before_open", "us_after_open"]
    market: Literal["XETR", "NASDAQ"]
    session_date: date
    scheduled_at: datetime
    session_open: datetime
    session_close: datetime
    early_close: bool
    calendar_source: str

    def __post_init__(self) -> None:
        require_aware(self.scheduled_at)
        require_aware(self.session_open)
        require_aware(self.session_close)
        if self.session_open >= self.session_close:
            raise ValueError("session must close after it opens")


@dataclass(frozen=True)
class SymbolSection:
    """Everything collected for one watched company in one run."""

    symbol: str
    name: str
    primary_market: str
    quote: Quote | None
    quote_status: SourceResult
    releases: tuple[NewsItem, ...]
    release_statuses: tuple[SourceResult, ...]  # empty: no official feed configured
    filings: tuple[NewsItem, ...]
    filing_status: SourceResult | None  # None: company does not file with the SEC

    @property
    def sources(self) -> tuple[SourceResult, ...]:
        extra = (self.filing_status,) if self.filing_status else ()
        return (self.quote_status,) + self.release_statuses + extra


@dataclass(frozen=True)
class Report:
    generated_at: datetime
    lookback_start: datetime
    lookback_basis: str
    sections: tuple[SymbolSection, ...]
    regulatory: tuple[NewsItem, ...]
    regulatory_statuses: tuple[SourceResult, ...]
    demo: bool = False
    checkpoint: Checkpoint | None = None
    dedup_note: str = ""  # non-empty when earlier-report memory was unavailable

    def __post_init__(self) -> None:
        require_aware(self.generated_at)
        require_aware(self.lookback_start)
        if self.lookback_start > self.generated_at:
            raise ValueError("lookback cannot start after report time")
        symbols = [section.symbol for section in self.sections]
        if len(symbols) != len(set(symbols)):
            raise ValueError("duplicate symbol section")

    @property
    def sources(self) -> tuple[SourceResult, ...]:
        return tuple(source for section in self.sections for source in section.sources) + self.regulatory_statuses
