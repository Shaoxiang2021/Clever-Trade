"""Email delivery: build the message, preview it as .eml, or send it over SMTP.

Sending only happens when the caller asks for it explicitly. Credentials come from
the environment (local .env during development) and are never printed or stored.
"""

from __future__ import annotations

import os
import re
import smtplib
import ssl
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid
from zoneinfo import ZoneInfo

from clever_trade.models import Report


BERLIN = ZoneInfo("Europe/Berlin")
SUBJECT_PREFIX = "[Clever-Trade]"


def subject_prefix(environ: Mapping[str, str] = os.environ) -> str:
    """Non-production cloud environments are marked so test mail is never mistaken for prod."""
    stage = environ.get("APP_ENV", "")
    return f"{SUBJECT_PREFIX}[{stage.upper()}]" if stage and stage != "prod" and stage.isalnum() else SUBJECT_PREFIX
_SHORT_LABELS = {
    "xetra_after_open": "Xetra 开盘后",
    "us_before_open": "美股开盘前",
    "us_after_open": "美股开盘后",
}
DRY_RUN_RECIPIENT = "dry-run@example.invalid"
DEFAULT_SMTP_HOST = "smtp.gmail.com"
DEFAULT_SMTP_PORT = 465
_ADDRESS = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")


def valid_address(value: str) -> bool:
    return bool(_ADDRESS.match(value))


def subject_for(report: Report) -> str:
    """Built only from counts and fixed labels; no external text reaches the header."""
    label = _SHORT_LABELS[report.checkpoint.code] if report.checkpoint else "手动运行"
    day = report.generated_at.astimezone(BERLIN).date().isoformat()
    def fresh(items):
        return [item for item in items if item.previously_reported_at is None]
    filings = sum(len(fresh(section.filings)) for section in report.sections)
    releases = sum(len(fresh(section.releases)) for section in report.sections)
    relevant = sum("possibly relevant" in item.tags for item in fresh(report.regulatory))
    parts = [f"{subject_prefix()}{'（演示）' if report.demo else ''} {label} {day}",
             f"新公告 {releases}", f"新 SEC {filings}", f"新监管可能相关 {relevant}"]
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



class MailConfigError(ValueError):
    """Names what is missing or invalid; never includes a configured value."""


@dataclass(frozen=True)
class MailSettings:
    host: str
    port: int
    user: str
    mail_from: str
    mail_to: str
    password: str = field(repr=False)


def _address(environ: Mapping[str, str], name: str, fallback: str | None = None) -> str:
    value = (environ.get(name) or fallback or "").strip()
    if not value:
        raise MailConfigError(f"{name} is not set")
    if not valid_address(value):
        raise MailConfigError(f"{name} is not a valid email address")
    return value


def dry_run_addresses(environ: Mapping[str, str] = os.environ) -> tuple[str, str]:
    """Preview works without any mail configuration; configured addresses are used when present."""
    mail_to = (environ.get("MAIL_TO") or "").strip()
    mail_to = mail_to if valid_address(mail_to) else DRY_RUN_RECIPIENT
    mail_from = (environ.get("MAIL_FROM") or environ.get("SMTP_USER") or "").strip()
    return (mail_from if valid_address(mail_from) else DRY_RUN_RECIPIENT), mail_to


def settings_from_env(environ: Mapping[str, str] = os.environ) -> MailSettings:
    user = _address(environ, "SMTP_USER")
    password = "".join((environ.get("SMTP_APP_PASSWORD") or "").split())  # Gmail shows it in groups of four
    if not password:
        raise MailConfigError("SMTP_APP_PASSWORD is not set")
    host = (environ.get("SMTP_HOST") or DEFAULT_SMTP_HOST).strip()
    if not re.fullmatch(r"[A-Za-z0-9.\-]+", host):
        raise MailConfigError("SMTP_HOST is not a valid host name")
    port_raw = (environ.get("SMTP_PORT") or str(DEFAULT_SMTP_PORT)).strip()
    if not port_raw.isdigit() or not 1 <= int(port_raw) <= 65535:
        raise MailConfigError("SMTP_PORT is not a valid port")
    return MailSettings(
        host=host, port=int(port_raw), user=user,
        mail_from=_address(environ, "MAIL_FROM", user), mail_to=_address(environ, "MAIL_TO"),
        password=password,
    )


def write_eml(message: EmailMessage, path: Path) -> Path:
    """Write a preview that any mail client can open; never overwrites."""
    with path.open("xb") as target:
        target.write(message.as_bytes())
    return path


@dataclass(frozen=True)
class DeliveryResult:
    status: Literal["sent", "skipped", "error"]
    detail: str


def _connect(settings: MailSettings) -> smtplib.SMTP:
    context = ssl.create_default_context()
    if settings.port == 465:
        return smtplib.SMTP_SSL(settings.host, settings.port, timeout=30, context=context)
    connection = smtplib.SMTP(settings.host, settings.port, timeout=30)
    connection.starttls(context=context)
    return connection


def send_message(message: EmailMessage, settings: MailSettings, marker: Path) -> DeliveryResult:
    """Send once per report. The marker is written only after the server accepted the message."""
    if marker.exists():
        return DeliveryResult("skipped", "already sent for this report; not sending again")
    try:
        with _connect(settings) as connection:
            connection.login(settings.user, settings.password)
            refused = connection.send_message(message, from_addr=settings.mail_from, to_addrs=[settings.mail_to])
    except smtplib.SMTPAuthenticationError:
        return DeliveryResult("error", "SMTP login failed; check SMTP_USER and the app password")
    except smtplib.SMTPException as exc:
        return DeliveryResult("error", f"SMTP error ({type(exc).__name__})")
    except (OSError, TimeoutError):
        return DeliveryResult("error", "network error or timeout while sending")
    if refused:
        return DeliveryResult("error", "recipient refused by SMTP server")
    try:
        with marker.open("x", encoding="utf-8") as target:
            target.write(f"accepted {datetime.now(timezone.utc).isoformat()} {message['Message-ID']}\n")
    except FileExistsError:
        pass
    return DeliveryResult("sent", "accepted by the SMTP server; arrival in the inbox is not confirmed")
