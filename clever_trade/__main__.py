"""Manual local entry point; no scheduler, email or brokerage access."""

from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import os
from pathlib import Path
from uuid import uuid4

from clever_trade.models import NewsItem, Quote, Report, SourceResult
from clever_trade.reporting import render_evidence_json, render_markdown
from clever_trade.schedule import BERLIN, CHECKPOINT_LABELS, plan_checkpoints, resolve_checkpoint
from clever_trade.sources import collect_nvidia_news, collect_twelve_data_quote


def fixture_report() -> Report:
    now = datetime(2026, 12, 9, 15, 2, tzinfo=timezone.utc)
    return Report(
        symbol="NVDA", generated_at=now, lookback_start=now - timedelta(hours=24),
        quote=Quote(
            symbol="NVDA", venue="FICTIONAL TEST VENUE", currency="USD", session="regular",
            source="FICTIONAL FIXTURE", source_url="https://example.invalid/fixture",
            bar_start=now - timedelta(minutes=1), fetched_at=now,
            price=Decimal("100.00"), volume=500, volume_interval="1 minute",
            volume_scope="FICTIONAL TEST DATA; not a market-wide figure",
        ),
        news=(NewsItem(
            "演示公告（虚构）", "https://example.invalid/fixture-news", "FICTIONAL FIXTURE",
            now - timedelta(hours=2), now, "publisher_claim",
        ),),
        sources=(SourceResult("FICTIONAL FIXTURE", "ok", "offline test data only", now),),
        demo=True,
    )


def live_report(lookback_hours: int, checkpoint_code: str | None = None, now: datetime | None = None) -> Report:
    now = now or datetime.now(timezone.utc)
    checkpoint = resolve_checkpoint(checkpoint_code, now) if checkpoint_code else None
    lookback_start = now - timedelta(hours=lookback_hours)
    news, news_status = collect_nvidia_news(now, lookback_start)
    quote, quote_status = collect_twelve_data_quote(now, os.environ.get("TWELVE_DATA_API_KEY"))
    return Report("NVDA", now, lookback_start, quote, news, (quote_status, news_status), checkpoint=checkpoint)


def print_plan(day: date) -> None:
    checkpoints = plan_checkpoints(day)
    print(f"{day.isoformat()} 计划时间（Europe/Berlin；以 Xetra 常规交易 09:00 开盘为基准）")
    if not any(item.market == "XETR" for item in checkpoints):
        print("Xetra：休市，无德国开盘后时间点")
    if not any(item.market == "NASDAQ" for item in checkpoints):
        print("Nasdaq：休市，无美股开盘前后时间点")
    for checkpoint in checkpoints:
        local_time = checkpoint.scheduled_at.astimezone(BERLIN).strftime("%Y-%m-%d %H:%M %Z")
        early_close = "；当日提前收盘" if checkpoint.early_close else ""
        print(f"{CHECKPOINT_LABELS[checkpoint.code]}：{local_time}{early_close}")
        print(f"  日历参考：{checkpoint.calendar_source}")
    print("仅为计划时间；临时停市或交易所改期须以交易所最新公告为准。")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="NVDA read-only local information brief")
    parser.add_argument("--mode", choices=("demo", "live", "plan"), required=True)
    parser.add_argument("--output-dir", type=Path, default=Path("reports"))
    parser.add_argument("--lookback-hours", type=int, default=24)
    parser.add_argument("--date", help="plan mode only: Berlin date in YYYY-MM-DD format (default: today)")
    parser.add_argument("--checkpoint", choices=tuple(CHECKPOINT_LABELS), help="live mode only: mark a run within 5 minutes of this checkpoint")
    args = parser.parse_args(argv)
    if not 1 <= args.lookback_hours <= 168:
        parser.error("--lookback-hours must be between 1 and 168")
    if args.date and args.mode != "plan":
        parser.error("--date is only valid with --mode plan")
    if args.checkpoint and args.mode != "live":
        parser.error("--checkpoint is only valid with --mode live")
    if args.mode == "plan":
        try:
            day = date.fromisoformat(args.date) if args.date else datetime.now(BERLIN).date()
            print_plan(day)
        except ValueError as exc:
            parser.error(str(exc))
        return 0
    try:
        report = fixture_report() if args.mode == "demo" else live_report(args.lookback_hours, args.checkpoint)
    except ValueError as exc:
        parser.error(str(exc))
    args.output_dir.mkdir(parents=True, exist_ok=True)
    checkpoint_name = f"{report.checkpoint.code}-" if report.checkpoint else ""
    run_name = f"nvda-{checkpoint_name}{report.generated_at.strftime('%Y%m%dT%H%M%SZ')}-{uuid4().hex[:8]}"
    markdown_path = args.output_dir / f"{run_name}.md"
    evidence_path = args.output_dir / f"{run_name}.json"
    with markdown_path.open("x", encoding="utf-8") as target:
        target.write(render_markdown(report))
    with evidence_path.open("x", encoding="utf-8") as target:
        target.write(render_evidence_json(report))
    print(f"Report: {markdown_path}")
    print(f"Evidence: {evidence_path}")
    for source in report.sources:
        print(f"{source.source}: {source.status} ({source.detail})")
    return 0 if args.mode == "demo" or any(source.status == "ok" for source in report.sources) else 2


if __name__ == "__main__":
    raise SystemExit(main())
