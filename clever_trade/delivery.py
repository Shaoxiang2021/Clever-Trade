"""Email delivery: build the message, preview it as .eml, or send it over SMTP.

Sending only happens when the caller asks for it explicitly. Credentials come from
the environment (local .env during development) and are never printed or stored.
"""

from __future__ import annotations

import re
from datetime import datetime
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid
from zoneinfo import ZoneInfo

from clever_trade.models import Report


BERLIN = ZoneInfo("Europe/Berlin")
SUBJECT_PREFIX = "[Clever-Trade]"
_SHORT_LABELS = {
    "xetra_after_open": "Xetra 开盘后",
    "us_before_open": "美股开盘前",
    "us_after_open": "美股开盘后",
}
_ADDRESS = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")


def valid_address(value: str) -> bool:
    return bool(_ADDRESS.match(value))


def subject_for(report: Report) -> str:
    """Built only from counts and fixed labels; no external text reaches the header."""
    label = _SHORT_LABELS[report.checkpoint.code] if report.checkpoint else "手动运行"
    day = report.generated_at.astimezone(BERLIN).date().isoformat()
    filings = sum(len(section.filings) for section in report.sections)
    releases = sum(len(section.releases) for section in report.sections)
    relevant = sum("possibly relevant" in item.tags for item in report.regulatory)
    parts = [f"{SUBJECT_PREFIX}{'（演示）' if report.demo else ''} {label} {day}",
             f"公告 {releases}", f"SEC {filings}", f"监管可能相关 {relevant}"]
    if any(source.status == "error" for source in report.sources):
        parts.append("⚠ 部分来源失败")
    return " · ".join(parts)


def build_message(
    report: Report,
    run_name: str,
    text_body: str,
    html_body: str,
    evidence_json: str,
    mail_from: str,
    mail_to: str,
) -> EmailMessage:
    for address in (mail_from, mail_to):
        if not valid_address(address):
            raise ValueError("invalid email address")
    if not re.fullmatch(r"[A-Za-z0-9_.\-]+", run_name):
        raise ValueError("invalid run name")
    message = EmailMessage()
    message["Subject"] = subject_for(report)
    message["From"] = mail_from
    message["To"] = mail_to
    message["Date"] = format_datetime(datetime.now(BERLIN))
    message["Message-ID"] = make_msgid(idstring=run_name, domain="clever-trade.local")
    message["X-Clever-Trade-Run"] = run_name
    message.set_content(text_body, subtype="plain", charset="utf-8")
    message.add_alternative(html_body, subtype="html", charset="utf-8")
    message.add_attachment(
        evidence_json.encode("utf-8"), maintype="application", subtype="json", filename=f"{run_name}.json",
    )
    return message

