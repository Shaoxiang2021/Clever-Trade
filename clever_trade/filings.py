"""Read-only SEC EDGAR filing metadata collector.

Only filing metadata (form type, 8-K item numbers, acceptance time, link) is
used. Filing bodies are not downloaded or interpreted. Labels are fixed
translations of SEC form and item definitions, not judgments of impact.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone

from clever_trade.models import NewsItem, SourceResult
from clever_trade.sources import Fetch, _failure, http_get


NVIDIA_CIK = 1045810
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
ARCHIVE_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/"
USER_AGENT_ENV = "SEC_USER_AGENT"

FORM_LABELS = {
    "8-K": "重大事件报告",
    "10-Q": "季度报告",
    "10-K": "年度报告",
    "NT 10-Q": "季报延迟申报通知",
    "NT 10-K": "年报延迟申报通知",
    "3": "新任内部人初始持股申报",
    "4": "内部人持股变动申报",
    "144": "内部人拟出售受限股票通知",
    "S-3": "证券发行注册",
    "S-3ASR": "证券发行注册（自动生效）",
    "SC 13D": "持股超过 5%（非被动投资）",
    "SC 13G": "持股超过 5%（被动投资）",
    "SCHEDULE 13D": "持股超过 5%（非被动投资）",
    "SCHEDULE 13G": "持股超过 5%（被动投资）",
}
PROSPECTUS_PREFIX = "424B"

EIGHT_K_ITEMS = {
    "1.01": "签订重大协议",
    "1.02": "终止重大协议",
    "1.05": "重大网络安全事件",
    "2.01": "完成收购或出售资产",
    "2.02": "经营业绩与财务状况（财报）",
    "2.03": "新增重大债务或表外义务",
    "2.04": "债务加速到期等触发事件",
    "2.05": "退出或处置活动成本（重组）",
    "2.06": "重大资产减值",
    "3.01": "退市或不满足持续上市标准通知",
    "3.02": "未注册的股权销售",
    "3.03": "证券持有人权利重大变更",
    "4.01": "更换审计师",
    "4.02": "此前财报不可再依赖",
    "5.01": "控制权变更",
    "5.02": "董事或高管变动",
    "5.03": "公司章程修订或会计年度变更",
    "5.07": "股东投票结果",
    "7.01": "Reg FD 披露",
    "8.01": "其他事项",
    "9.01": "财务报表与附件",
}

_ACCESSION = re.compile(r"^\d{10}-\d{2}-\d{6}$")
_DOCUMENT = re.compile(r"^[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*$")
_ITEM = re.compile(r"^\d\.\d{2}$")


def user_agent_from_env() -> str | None:
    """SEC requires a declared contact in the User-Agent; it is never written to reports."""
    value = (os.environ.get(USER_AGENT_ENV) or "").strip()
    if not value or "@" not in value or len(value) > 200 or not value.isprintable():
        return None
    return value


def form_label(form: str) -> str | None:
    base, amended = (form[:-2], True) if form.endswith("/A") else (form, False)
    if base.startswith(PROSPECTUS_PREFIX):
        label = "发行说明书补充"
    else:
        label = FORM_LABELS.get(base)
    if label is None:
        return None
    return f"{label}（修正）" if amended else label


def item_labels(raw_items: str) -> tuple[tuple[str, str], ...]:
    labels = []
    for code in (part.strip() for part in raw_items.split(",")):
        if _ITEM.match(code):
            labels.append((code, EIGHT_K_ITEMS.get(code, "未映射的事项")))
    return tuple(labels)


def _filing_url(cik: int, accession: str, document: str) -> str:
    base = ARCHIVE_URL.format(cik=cik, accession=accession.replace("-", ""))
    if document and _DOCUMENT.match(document) and ".." not in document:
        return base + document
    return base


def collect_sec_filings(
    now: datetime,
    lookback_start: datetime,
    user_agent: str | None,
    cik: int = NVIDIA_CIK,
    subject: str = "NVDA",
    fetch: Fetch = http_get,
) -> tuple[tuple[NewsItem, ...], SourceResult]:
    source = f"SEC EDGAR ({subject})"
    if not user_agent:
        return (), SourceResult(source, "unavailable", f"{USER_AGENT_ENV} not configured", now)
    try:
        raw = fetch(SUBMISSIONS_URL.format(cik=cik), {"User-Agent": user_agent}, 5_000_000)
        payload = json.loads(raw)
        if not isinstance(payload, dict) or str(payload.get("cik", "")).lstrip("0") != str(cik):
            raise ValueError("unexpected company")
        recent = payload["filings"]["recent"]
        columns = [recent[key] for key in ("form", "accessionNumber", "acceptanceDateTime", "items", "primaryDocument")]
        if not all(isinstance(column, list) for column in columns) or len({len(column) for column in columns}) != 1:
            raise ValueError("inconsistent filing columns")
        found: dict[str, NewsItem] = {}
        for form, accession, accepted_raw, raw_items, document in zip(*columns):
            if not isinstance(form, str) or not isinstance(accession, str) or not _ACCESSION.match(accession):
                continue
            label = form_label(form)
            if label is None or not isinstance(accepted_raw, str):
                continue
            accepted = datetime.fromisoformat(accepted_raw.replace("Z", "+00:00"))
            if accepted.tzinfo is None:
                continue
            accepted = accepted.astimezone(timezone.utc)
            if not lookback_start <= accepted <= now:
                continue
            items = item_labels(raw_items) if form.startswith("8-K") and isinstance(raw_items, str) else ()
            title = f"{subject} 提交 SEC {form}：{label}"
            if items:
                title += "；事项：" + "、".join(f"{code} {name}" for code, name in items)
            found[accession] = NewsItem(
                title=title,
                url=_filing_url(cik, accession, document if isinstance(document, str) else ""),
                publisher="SEC EDGAR",
                published_at=accepted,
                fetched_at=now,
                evidence_status="filing_metadata",
                category="sec_filing",
                subject=subject,
                tags=(form,) + tuple(f"{form} {code}" for code, _ in items),
                document_id=accession,
                publication_time_kind="sec_accepted",
                amendment=form.endswith("/A"),
            )
        news = tuple(sorted(found.values(), key=lambda entry: entry.published_at, reverse=True))
        return news, SourceResult(source, "ok", f"checked; {len(news)} tracked filing(s) in window", now)
    except (AttributeError, KeyError, ValueError, TypeError, OSError, TimeoutError) as exc:
        return (), SourceResult(source, "error", _failure(exc), now)
