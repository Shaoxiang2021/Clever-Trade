"""Evidence-carrying records used by collectors and report renderers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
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

    def __post_init__(self) -> None:
        require_aware(self.published_at)
        require_aware(self.fetched_at)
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
class Report:
    symbol: str
    generated_at: datetime
    lookback_start: datetime
    quote: Quote | None
    news: tuple[NewsItem, ...]
    sources: tuple[SourceResult, ...]
    demo: bool = False

    def __post_init__(self) -> None:
        require_aware(self.generated_at)
        require_aware(self.lookback_start)
        if self.lookback_start > self.generated_at:
            raise ValueError("lookback cannot start after report time")
