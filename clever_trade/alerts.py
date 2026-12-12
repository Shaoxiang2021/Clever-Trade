"""SEC instant alerts: new 8-K and Form 4 filings of the watchlist, one short email per poll.

Polled every few minutes in the cloud. Items already reported (by an earlier alert or
by a brief) are skipped, using the same sent-items record as the briefs. No email is
sent when nothing is new. Read-only: nothing here places orders.
"""

from __future__ import annotations

import argparse
import html
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid
from pathlib import Path
from uuid import uuid4

from clever_trade.config import AppConfig
from clever_trade.delivery import BERLIN, subject_prefix, valid_address
from clever_trade.filings import collect_sec_filings
from clever_trade.models import NewsItem, SourceResult
from clever_trade.sources import Fetch, http_get
from clever_trade.state import SeenState


ALERT_FORMS = frozenset({"8-K", "8-K/A", "4", "4/A"})
ALERT_LOOKBACK = timedelta(hours=24)
NOTE = "这里只是 SEC 文件的元数据；请打开原文核实内容。仅供个人研究，不构成投资建议。"


@dataclass(frozen=True)
class AlertBatch:
    items: tuple[NewsItem, ...]
    statuses: tuple[SourceResult, ...]

    @property
    def all_failed(self) -> bool:
        return bool(self.statuses) and all(status.status != "ok" for status in self.statuses)


def collect_alerts(
    now: datetime, config: AppConfig, user_agent: str | None, seen: SeenState, fetch: Fetch = http_get,
) -> AlertBatch:
    """New alert-worthy filings in the last 24 hours that no earlier email carried."""
    items: list[NewsItem] = []
    statuses = []
    for watch in config.watch:
        if watch.sec_cik is None:
            continue
        filings, status = collect_sec_filings(now, now - ALERT_LOOKBACK, user_agent, watch.sec_cik, watch.symbol, fetch)
        statuses.append(status)
        items += [item for item in filings if item.tags and item.tags[0] in ALERT_FORMS and item.url not in seen.entries]
    items.sort(key=lambda item: item.published_at)
    return AlertBatch(tuple(items), tuple(statuses))


def subject_for_alert(batch: AlertBatch) -> str:
    """Symbols come from the config and forms from the whitelist; no feed text reaches the header."""
    counts = Counter((item.subject, item.tags[0]) for item in batch.items)
    parts = [f"{symbol} {form}" + (f" ×{count}" if count > 1 else "") for (symbol, form), count in sorted(counts.items())]
    return f"{subject_prefix()} SEC 即时提醒 · " + " · ".join(parts)


def _when(value: datetime) -> str:
    return value.astimezone(BERLIN).strftime("%Y-%m-%d %H:%M %Z")


def render_alert_text(batch: AlertBatch) -> str:
    lines = ["SEC 即时提醒：关注股票有新的 8-K（重大事件）或 Form 4（内部人交易）文件。", ""]
    for item in batch.items:
        lines += [f"- {item.title}", f"  SEC 受理时间：{_when(item.published_at)}", "  原文：", f"  {item.url}", ""]
    failed = [status for status in batch.statuses if status.status != "ok"]
    if failed:
        lines += ["部分来源检查失败（不代表没有新文件）：" + "；".join(f"{s.source} {s.status}" for s in failed), ""]
    return "\n".join(lines + [NOTE, ""])


def render_alert_html(batch: AlertBatch) -> str:
    rows = "".join(
        f"<li><b>{html.escape(item.title)}</b><br>SEC 受理时间：{html.escape(_when(item.published_at))}<br>"
        + (f'<a href="{html.escape(item.url, quote=True)}">打开 SEC 原文</a>' if item.url.startswith("https://") else "")
        + "</li>"
        for item in batch.items
    )
    failed = [status for status in batch.statuses if status.status != "ok"]
    warning = (f"<p>部分来源检查失败（不代表没有新文件）：{html.escape('；'.join(f'{s.source} {s.status}' for s in failed))}</p>"
               if failed else "")
    return (f'<html><body style="font-family:sans-serif;font-size:14px"><p>SEC 即时提醒：关注股票有新的 8-K（重大事件）'
            f"或 Form 4（内部人交易）文件。</p><ul>{rows}</ul>{warning}<p style=\"color:#666\">{html.escape(NOTE)}</p></body></html>")


def build_alert_message(batch: AlertBatch, run_name: str, mail_from: str, mail_to: str) -> EmailMessage:
    for address in (mail_from, mail_to):
        if not valid_address(address):
            raise ValueError("invalid email address")
    if not re.fullmatch(r"[A-Za-z0-9_.\-]+", run_name):
        raise ValueError("invalid run name")
    message = EmailMessage()
    message["Subject"] = subject_for_alert(batch)
    message["From"] = mail_from
    message["To"] = mail_to
    message["Date"] = format_datetime(datetime.now(BERLIN))
    message["Message-ID"] = make_msgid(idstring=run_name, domain="clever-trade.local")
    message["X-Clever-Trade-Run"] = run_name
    message.set_content(render_alert_text(batch), subtype="plain", charset="utf-8")
    message.add_alternative(render_alert_html(batch), subtype="html", charset="utf-8")
    return message


def run_alert(state_location: str, output_dir: Path, send: bool, now: datetime | None = None,
              config: AppConfig | None = None, fetch: Fetch = http_get) -> int:
    """Exit codes: 0 done (sent, previewed or nothing new), 2 every SEC check failed or
    the sent-items record is unreadable, 3 sending failed."""
    from clever_trade.__main__ import remember_sent_urls
    from clever_trade.config import load_config
    from clever_trade.delivery import MailConfigError, dry_run_addresses, send_message, settings_from_env, write_eml
    from clever_trade.filings import user_agent_from_env
    from clever_trade.state import load_seen

    now = now or datetime.now(timezone.utc)
    config = config or load_config()
    seen = load_seen(state_location)
    if not seen.available:
        # Without the record every filing would look new and repeat every few minutes.
        print(f"Alert: not checked; {seen.problem}")
        return 2
    batch = collect_alerts(now, config, user_agent_from_env(), seen, fetch)
    for status in batch.statuses:
        print(f"{status.source}: {status.status} ({status.detail})")
    if batch.all_failed:
        return 2
    if not batch.items:
        print("Alert: nothing new")
        return 0
    run_name = f"alert-{now.strftime('%Y%m%dT%H%M%SZ')}-{uuid4().hex[:8]}"
    output_dir.mkdir(parents=True, exist_ok=True)
    if not send:
        mail_from, mail_to = dry_run_addresses()
        path = write_eml(build_alert_message(batch, run_name, mail_from, mail_to), output_dir / f"{run_name}.eml")
        print(f"Alert preview (not sent): {path}; {len(batch.items)} new filing(s)")
        return 0
    try:
        settings = settings_from_env()
    except MailConfigError as exc:
        print(f"Alert not sent: {exc}")
        return 3
    message = build_alert_message(batch, run_name, settings.mail_from, settings.mail_to)
    result = send_message(message, settings, output_dir / f"{run_name}.sent")
    print(f"Alert email {result.status}: {result.detail}; {len(batch.items)} new filing(s)")
    if result.status != "sent":
        return 3 if result.status == "error" else 0
    observations = {item.url: item.fetched_at for item in batch.items}
    remember_sent_urls(state_location, seen, observations, run_name, now, observations=observations)
    return 0


def main(argv: list[str] | None = None) -> int:
    from clever_trade.localenv import load_env_file
    from clever_trade.state import DEFAULT_STATE_PATH

    parser = argparse.ArgumentParser(description="SEC instant alert check (8-K, Form 4)")
    parser.add_argument("--output-dir", type=Path, default=Path("reports"))
    parser.add_argument("--state-file", default=str(DEFAULT_STATE_PATH))
    parser.add_argument("--send", action="store_true", help="send the alert email (default: write an .eml preview)")
    args = parser.parse_args(argv)
    load_env_file()
    return run_alert(args.state_file, args.output_dir, args.send)


if __name__ == "__main__":
    raise SystemExit(main())
