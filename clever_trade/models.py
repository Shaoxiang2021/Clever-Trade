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
    """Latest quote snapshot. Percentages are computed here from previous_close, not taken from the provider."""

    symbol: str
    venue: str
    currency: str
    session: Literal["open", "closed"]
    source: str
    source_url: str
    last_update: datetime
    fetched_at: datetime
    price: Decimal
    previous_close: Decimal | None
    open: Decimal | None
    day_high: Decimal | None
    day_low: Decimal | None
    week52_low: Decimal | None
    week52_high: Decimal | None
    volume: int | None
    volume_scope: str
    quality_flags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        require_aware(self.last_update)
        require_aware(self.fetched_at)
        for value in (self.price, self.previous_close, self.open, self.day_high, self.day_low, self.week52_low, self.week52_high):
            if value is not None and value <= 0:
                raise ValueError("prices must be positive")
        if self.volume is not None and self.volume < 0:
            raise ValueError("volume cannot be negative")

    @staticmethod
    def _pct(value: Decimal | None, base: Decimal | None) -> Decimal | None:
        if value is None or base is None:
            return None
        return ((value - base) / base * 100).quantize(Decimal("0.01"))

    @property
    def change_pct(self) -> Decimal | None:
        """Latest price versus previous close, in percent."""
        return self._pct(self.price, self.previous_close)

    @property
    def gap_pct(self) -> Decimal | None:
        """Opening gap versus previous close, in percent."""
        return self._pct(self.open, self.previous_close)


@dataclass(frozen=True)
class DisclosureExcerpt:
    id: str
    url: str
    document_id: str
    locator: str
    text: str


@dataclass(frozen=True)
class RevenueComparison:
    """Consolidated quarterly revenue amounts in millions of US dollars."""

    fiscal_period: str
    kind: Literal["actual", "guidance"]
    current_evidence_id: str
    current_midpoint: Decimal
    current_lower: Decimal
    current_upper: Decimal
    prior_excerpt: DisclosureExcerpt | None = None
    prior_published_at: datetime | None = None
    prior_midpoint: Decimal | None = None
    prior_lower: Decimal | None = None
    prior_upper: Decimal | None = None
    delta_from_prior_midpoint: Decimal | None = None
    delta_from_prior_upper: Decimal | None = None
    comparison_detail: str = ""
    currency: str = "USD"
    unit: str = "million"


@dataclass(frozen=True)
class RevenueFactCheck:
    status: Literal["matched", "different", "unavailable"]
    detail: str
    url: str
    document_id: str | None = None
    available_at: datetime | None = None
    value_usd: Decimal | None = None
    period_end: date | None = None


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
    event_id: str | None = None
    document_id: str | None = None
    excerpts: tuple[DisclosureExcerpt, ...] = ()
    body_status: Literal["unavailable", "excerpt"] | None = None
    body_detail: str = ""
    revenue_comparisons: tuple[RevenueComparison, ...] = ()
    revenue_fact_check: RevenueFactCheck | None = None
    publication_precision: Literal["date", "timestamp"] = "timestamp"
    publication_time_kind: Literal["published", "sec_accepted", "feed_updated"] = "published"
    amendment: bool = False
    first_observed_at: datetime | None = None
    effective_on: date | None = None

    def __post_init__(self) -> None:
        require_aware(self.published_at)
        require_aware(self.fetched_at)
        if self.previously_reported_at is not None:
            require_aware(self.previously_reported_at)
        if self.first_observed_at is not None:
            require_aware(self.first_observed_at)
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
    source_url: str | None = None

    def __post_init__(self) -> None:
        require_aware(self.checked_at)
        if self.source_url is not None and not self.source_url.startswith("https://"):
            raise ValueError("source URL must be HTTPS")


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
    benchmark: str | None = None  # symbol of a MarketQuote to compare against
    manual_disclosure_status: SourceResult | None = None

    @property
    def sources(self) -> tuple[SourceResult, ...]:
        extra = tuple(status for status in (self.filing_status, self.manual_disclosure_status) if status is not None)
        return (self.quote_status,) + self.release_statuses + extra


@dataclass(frozen=True)
class MarketQuote:
    """Index or sector reference (an ETF) used for relative strength."""

    symbol: str
    name: str
    quote: Quote | None
    status: SourceResult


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
    market: tuple[MarketQuote, ...] = ()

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
        market = tuple(item.status for item in self.market)
        return market + tuple(source for section in self.sections for source in section.sources) + self.regulatory_statuses
