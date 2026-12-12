"""Compare verified NVIDIA quarterly revenue disclosures at a fixed information cutoff."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Literal

from clever_trade.earnings import _read_earnings
from clever_trade.filings import NVIDIA_CIK, collect_sec_filings
from clever_trade.models import DisclosureExcerpt, NewsItem, RevenueComparison, RevenueFactCheck
from clever_trade.sources import Fetch, _failure, http_get


FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK0001045810.json"
REVENUE_CONCEPTS = ("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet")
QUARTERS = ("first", "second", "third", "fourth")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December")
_PERIOD = re.compile(r"(first|second|third|fourth) quarter (?:of )?fiscal (20\d{2})", re.I)
_ACTUAL = re.compile(
    r"^Q([1-4]) Fiscal (20\d{2}) Summary\b.*?\)\s+Q([1-4]) FY(\d{2})\b.*?\bRevenue\s*\$\s*([\d,]+)$", re.I,
)
_GUIDANCE = re.compile(
    r"Revenue is expected to be\s*\$\s*(\d+(?:\.\d+)?)\s+(billion|million),?\s+plus or minus\s+(\d+(?:\.\d+)?)%",
    re.I,
)


@dataclass(frozen=True)
class _Amount:
    excerpt: DisclosureExcerpt
    period: str
    kind: Literal["actual", "guidance"]
    midpoint: Decimal
    lower: Decimal
    upper: Decimal


def _period(text: str) -> str | None:
    match = _PERIOD.search(text)
    if match is None:
        return None
    quarter, year = match.groups()
    return f"FY{year}-Q{QUARTERS.index(quarter.lower()) + 1}"


def _amounts(item: NewsItem) -> tuple[_Amount, ...]:
    parts = {excerpt.id.rsplit(":", 1)[-1]: excerpt for excerpt in item.excerpts}
    amounts = []
    actual = parts.get("actual")
    title = parts.get("title")
    period = _period(title.text) if title else None
    if actual and period and (match := _ACTUAL.fullmatch(actual.text)):
        quarter, year, column_quarter, column_year, raw_value = match.groups()
        if period == f"FY{year}-Q{quarter}" and (quarter, year[-2:]) == (column_quarter, column_year):
            value = Decimal(raw_value.replace(",", ""))
            amounts.append(_Amount(actual, period, "actual", value, value, value))
    outlook = parts.get("outlook")
    period = _period(outlook.text) if outlook else None
    if outlook and period and (match := _GUIDANCE.search(outlook.text)):
        value = Decimal(match[1]) * (1000 if match[2].lower() == "billion" else 1)
        tolerance = Decimal(match[3]) / 100
        amounts.append(_Amount(outlook, period, "guidance", value, value * (1 - tolerance), value * (1 + tolerance)))
    return tuple(amounts)


def _comparisons(current: NewsItem, historical: tuple[NewsItem, ...]) -> tuple[RevenueComparison, ...]:
    guidance = [(item.published_at, amount) for item in historical if item.published_at < current.published_at
                for amount in _amounts(item) if amount.kind == "guidance"]
    results = []
    for amount in _amounts(current):
        common = (amount.period, amount.kind, amount.excerpt.id, amount.midpoint, amount.lower, amount.upper)
        match = max(((stamp, prior) for stamp, prior in guidance if prior.period == amount.period),
                    key=lambda pair: pair[0], default=None)
        if match is None:
            results.append(RevenueComparison(*common, comparison_detail="已核对的历史附件没有同财季的可比指引"))
            continue
        stamp, prior = match
        if amount.kind == "actual":
            detail = "本季实际营收对同财季的前次已核实公司指引"
        elif (amount.lower, amount.upper) == (prior.lower, prior.upper):
            detail = "同财季指引区间与前次已核实披露一致"
        else:
            detail = "同财季指引区间较前次已核实披露变化"
        results.append(RevenueComparison(*common, prior.excerpt, stamp, prior.midpoint, prior.lower, prior.upper,
                                         amount.midpoint - prior.midpoint, amount.upper - prior.upper, detail))
    return tuple(results)


def _period_end(filing: NewsItem) -> date | None:
    for excerpt in filing.excerpts:
        if excerpt.id.endswith(":period-end"):
            month, day, year = excerpt.text.split()[-3:]
            return date(int(year), MONTHS.index(month) + 1, int(day.rstrip(",")))
    return None


def _fact_check(filing: NewsItem, facts: dict, available: dict[str, datetime]) -> RevenueFactCheck | None:
    actual = next((amount for amount in _amounts(filing) if amount.kind == "actual"), None)
    if actual is None:
        return None
    end = _period_end(filing)
    candidates = []
    for name in REVENUE_CONCEPTS:
        for record in facts.get(name, {}).get("units", {}).get("USD", ()):
            if not end or record.get("end") != end.isoformat() or record.get("accn") not in available:
                continue
            start = date.fromisoformat(record["start"])
            if record.get("form") in {"10-Q", "10-K", "10-Q/A", "10-K/A"} and 75 <= (end - start).days <= 110:
                candidates.append(record)
    if not candidates:
        return RevenueFactCheck("unavailable", "截止时未核实同一期间的结构化营收", FACTS_URL, period_end=end)
    latest = max(candidates, key=lambda row: available[row["accn"]])
    value = Decimal(latest["val"])
    stamp = available[latest["accn"]]
    if any(available[row["accn"]] == stamp and Decimal(row["val"]) != value for row in candidates):
        return RevenueFactCheck("unavailable", "同一接受时刻的结构化营收存在冲突", FACTS_URL, period_end=end)
    matching = value == actual.midpoint * 1_000_000
    return RevenueFactCheck("matched" if matching else "different",
                            "与财报附件一致" if matching else "与财报附件不同，需查明版本或口径",
                            FACTS_URL, latest["accn"], stamp, value, end)


def compare_earnings_revenue(
    filings: tuple[NewsItem, ...], now: datetime, user_agent: str | None, fetch: Fetch = http_get
) -> tuple[NewsItem, ...]:
    current = [item for item in filings
               if item.subject == "NVDA" and item.published_at <= now and _amounts(item)]
    if not current or not user_agent:
        return filings
    history, status = collect_sec_filings(now, now - timedelta(days=180), user_agent, NVIDIA_CIK, "NVDA", fetch)
    newest_current = max(item.published_at for item in current)
    already_read = {item.url for item in current}
    candidates = [item for item in history if item.published_at < newest_current and item.url not in already_read
                  and {"8-K 2.02", "8-K/A 2.02"}.intersection(item.tags)]
    earlier = tuple(_read_earnings(item, user_agent, fetch)[0] for item in candidates[:3])
    historical = (*current, *earlier)
    try:
        payload = json.loads(fetch(FACTS_URL, {"User-Agent": user_agent}, 8_000_000))
        if str(payload["cik"]).lstrip("0") != str(NVIDIA_CIK):
            raise ValueError("unexpected company")
        facts = payload["facts"]["us-gaap"]
        # Comparison to facts is allowed only after the referenced filing has been accepted.
        accepted = {item.document_id: item.published_at for item in history if item.document_id
                    and {"10-Q", "10-K", "10-Q/A", "10-K/A"}.intersection(item.tags)}
        checks = {item.url: _fact_check(item, facts, accepted) for item in current}
    except (ArithmeticError, AttributeError, KeyError, TypeError, ValueError, OSError) as exc:
        checks = {item.url: RevenueFactCheck("unavailable", _failure(exc), FACTS_URL) for item in current}
    coverage_limited = (status.status != "ok" or len(earlier) < len(candidates)
                        or any(not any(amount.kind == "guidance" for amount in _amounts(item)) for item in earlier))
    updates = {}
    for item in current:
        comparisons = _comparisons(item, historical)
        if coverage_limited:
            comparisons = tuple(replace(result, comparison_detail=result.comparison_detail + "；历史读取不完整")
                                for result in comparisons)
        updates[item.url] = replace(item, revenue_comparisons=comparisons, revenue_fact_check=checks[item.url])
    return tuple(updates.get(item.url, item) for item in filings)
