"""Manual local entry point; no scheduler, email or brokerage access."""

from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import os
from pathlib import Path
from uuid import uuid4

from clever_trade.config import DEFAULT_PATH, AppConfig, ConfigError, Watch, load_config, verify_sec_ciks
from clever_trade.delivery import MailConfigError, build_message, dry_run_addresses, send_message, settings_from_env, write_eml
from clever_trade.earnings import enrich_earnings
from clever_trade.filings import collect_sec_filings, user_agent_from_env
from clever_trade.localenv import load_env_file
from clever_trade.models import MarketQuote, NewsItem, Quote, Report, SourceResult, SymbolSection
from clever_trade.regulatory import collect_bis_documents
from clever_trade.revenue import compare_earnings_revenue
from clever_trade.reporting import render_evidence_json, render_html, render_markdown
from clever_trade.schedule import BERLIN, CHECKPOINT_LABELS, auto_lookback_start, plan_checkpoints, resolve_checkpoint
from clever_trade.sources import collect_feed, collect_twelve_data_quote
from clever_trade.state import DEFAULT_STATE_PATH, StateConflict, annotate_report, load_seen, record_seen, report_items


def fixture_report() -> Report:
    now = datetime(2026, 12, 9, 15, 2, tzinfo=timezone.utc)
    fixture = SourceResult("FICTIONAL FIXTURE", "ok", "offline test data only", now)
    first = SymbolSection(
        symbol="DEMO", name="Fictional Demo Corp", primary_market="XNAS",
        quote=Quote(
            symbol="DEMO", venue="FICTIONAL TEST VENUE", currency="USD", session="open",
            source="FICTIONAL FIXTURE", source_url="https://example.invalid/fixture",
            last_update=now - timedelta(minutes=1), fetched_at=now,
            price=Decimal("100.00"), previous_close=Decimal("102.00"), open=Decimal("101.00"),
            day_high=Decimal("101.50"), day_low=Decimal("99.50"),
            week52_low=Decimal("60.00"), week52_high=Decimal("140.00"), volume=500,
            volume_scope="FICTIONAL TEST DATA; not a market-wide figure",
        ),
        quote_status=fixture,
        releases=(NewsItem(
            "演示公告（虚构）", "https://example.invalid/fixture-news", "FICTIONAL FIXTURE",
            now - timedelta(hours=2), now, "publisher_claim", "company_release", "DEMO",
        ),),
        release_statuses=(fixture,),
        filings=(NewsItem(
            "DEMO 提交 SEC 8-K：重大事件报告；事项：8.01 其他事项（虚构）", "https://example.invalid/fixture-filing",
            "FICTIONAL FIXTURE", now - timedelta(hours=3), now, "filing_metadata", "sec_filing", "DEMO", ("8-K", "8-K 8.01"),
        ),),
        filing_status=fixture,
        benchmark="DEMOIDX",
    )
    second = SymbolSection(
        symbol="DEMOX", name="Fictional Xetra AG", primary_market="XETR",
        quote=None, quote_status=SourceResult("FICTIONAL FIXTURE", "unavailable", "no quote source configured", now),
        releases=(), release_statuses=(), filings=(), filing_status=None,
    )
    return Report(
        generated_at=now, lookback_start=now - timedelta(hours=24), lookback_basis="演示：固定 24 小时",
        sections=(first, second),
        regulatory=(NewsItem(
            "BIS 通知：Fictional semiconductor notice", "https://example.invalid/fixture-regulation",
            "FICTIONAL FIXTURE", now - timedelta(hours=5), now, "official_publication", "regulator", "BIS",
            ("Notice", "publication date only", "possibly relevant", "keyword:semiconductor"),
        ),),
        regulatory_statuses=(fixture,),
        demo=True,
        market=(MarketQuote("DEMOIDX", "虚构指数（DEMOIDX）", Quote(
            symbol="DEMOIDX", venue="FICTIONAL TEST VENUE", currency="USD", session="open",
            source="FICTIONAL FIXTURE", source_url="https://example.invalid/fixture-index",
            last_update=now - timedelta(minutes=1), fetched_at=now,
            price=Decimal("201.00"), previous_close=Decimal("200.00"), open=Decimal("200.50"),
            day_high=None, day_low=None, week52_low=None, week52_high=None, volume=None,
            volume_scope="FICTIONAL TEST DATA",
        ), fixture),),
    )


def _collect_section(watch: Watch, now: datetime, lookback_start: datetime, sec_user_agent: str | None, quote_key: str | None) -> SymbolSection:
    if watch.quote_symbol:
        quote, quote_status = collect_twelve_data_quote(now, quote_key, symbol=watch.quote_symbol)
    else:
        quote, quote_status = None, SourceResult(f"行情 ({watch.symbol})", "unavailable", "no free quote source configured", now)
    releases: list[NewsItem] = []
    release_statuses = []
    for feed in watch.feeds:
        items, status = collect_feed(now, lookback_start, feed.url, feed.publisher, feed.link_prefix, watch.symbol)
        releases.extend(items)
        release_statuses.append(status)
    manual_disclosure = None
    if watch.manual_disclosure_url:
        manual_disclosure = SourceResult(
            f"法定披露 ({watch.symbol})", "unavailable", "本轮未覆盖，官方入口供人工核查",
            now, watch.manual_disclosure_url,
        )
    filings, filing_status = ((), None)
    if watch.sec_cik is not None:
        filings, filing_status = collect_sec_filings(now, lookback_start, sec_user_agent, watch.sec_cik, watch.symbol)
    filings, releases = enrich_earnings(filings, releases, sec_user_agent)
    filings = compare_earnings_revenue(filings, now, sec_user_agent)
    return SymbolSection(
        symbol=watch.symbol, name=watch.name, primary_market=watch.primary_market,
        quote=quote, quote_status=quote_status,
        releases=tuple(sorted(releases, key=lambda item: item.published_at, reverse=True)),
        release_statuses=tuple(release_statuses),
        filings=filings, filing_status=filing_status, benchmark=watch.benchmark,
        manual_disclosure_status=manual_disclosure,
    )


def live_report(
    lookback_hours: int | None = None,
    checkpoint_code: str | None = None,
    now: datetime | None = None,
    config: AppConfig | None = None,
) -> Report:
    now = now or datetime.now(timezone.utc)
    config = config or load_config()
    checkpoint = resolve_checkpoint(checkpoint_code, now) if checkpoint_code else None
    lookback = lookback_hours if lookback_hours is not None else config.lookback
    if lookback == "auto":
        lookback_start, basis = auto_lookback_start(now)
    else:
        lookback_start, basis = now - timedelta(hours=lookback), f"固定回看 {lookback} 小时"
    sec_user_agent = user_agent_from_env()
    quote_key = os.environ.get("TWELVE_DATA_API_KEY")
    market = tuple(
        MarketQuote(item.symbol, item.name, *collect_twelve_data_quote(now, quote_key, symbol=item.symbol))
        for item in config.benchmarks
    )
    sections = tuple(_collect_section(watch, now, lookback_start, sec_user_agent, quote_key) for watch in config.watch)
    regulatory: list[NewsItem] = []
    regulatory_statuses = []
    for regulator in config.regulators:
        items, status = collect_bis_documents(
            now, lookback_start, agency=regulator.agency, keywords=regulator.keywords,
            symbol_keywords=config.symbol_keywords(), name=regulator.name,
        )
        regulatory.extend(items)
        regulatory_statuses.append(status)
    return Report(
        generated_at=now, lookback_start=lookback_start, lookback_basis=basis, sections=sections,
        regulatory=tuple(regulatory), regulatory_statuses=tuple(regulatory_statuses), checkpoint=checkpoint,
        market=market,
    )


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


def check_config(config: AppConfig) -> int:
    print(f"配置有效：{len(config.watch)} 只主关注股票（上限 {config.max_primary}）；回看 {config.lookback}")
    for watch in config.watch:
        parts = [
            f"SEC CIK {watch.sec_cik}" if watch.sec_cik else "不在 SEC 申报",
            f"行情 {watch.quote_symbol}" if watch.quote_symbol else "无免费行情",
            f"{len(watch.feeds)} 个官方 feed",
        ]
        print(f"- {watch.symbol} {watch.name}（{watch.primary_market}）：{'；'.join(parts)}")
    for regulator in config.regulators:
        print(f"- 监管 {regulator.name}：{regulator.agency}；{len(regulator.keywords)} 个关键词")
    user_agent = user_agent_from_env()
    if not user_agent:
        print("未设置 SEC_USER_AGENT，跳过联网核对 CIK。")
        return 0
    try:
        problems = verify_sec_ciks(config, user_agent)
    except (ValueError, OSError, TimeoutError):
        print("SEC 代码表获取失败，CIK 未核对。")
        return 1
    for problem in problems:
        print(f"CIK 问题：{problem}")
    print("CIK 与 SEC 官方代码表一致。" if not problems else "请修正以上 CIK 问题。")
    return 1 if problems else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only local watchlist information brief")
    parser.add_argument("--mode", choices=("demo", "live", "plan", "check-config"), required=True)
    parser.add_argument("--config", type=Path, default=DEFAULT_PATH, help="watchlist TOML (default: config/watchlist.toml)")
    parser.add_argument("--output-dir", type=Path, default=Path("reports"))
    parser.add_argument("--lookback-hours", type=int, help="override the configured lookback (1-168 hours)")
    parser.add_argument("--date", help="plan mode only: Berlin date in YYYY-MM-DD format (default: today)")
    parser.add_argument("--checkpoint", choices=tuple(CHECKPOINT_LABELS), help="live mode only: mark a run within 5 minutes of this checkpoint")
    email = parser.add_mutually_exclusive_group()
    email.add_argument("--email-dry-run", action="store_true", help="demo/live: also write the email as a .eml preview; nothing is sent")
    email.add_argument("--send", action="store_true", help="demo/live: send the report email to MAIL_TO (explicit opt-in)")
    parser.add_argument("--state-file", default=str(DEFAULT_STATE_PATH), help="live mode: memory of items already sent; a path or s3://bucket/key (default: data/state/seen.json)")
    args = parser.parse_args(argv)
    if (args.email_dry_run or args.send) and args.mode not in ("demo", "live"):
        parser.error("--email-dry-run and --send are only valid with --mode demo or live")
    if args.lookback_hours is not None and not 1 <= args.lookback_hours <= 168:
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
    config = None
    if args.mode == "demo" and (args.email_dry_run or args.send):
        try:
            load_env_file()
        except (ValueError, OSError) as exc:
            parser.error(f"cannot read local .env: {exc}")
    if args.mode in ("live", "check-config"):
        try:
            load_env_file()
            config = load_config(args.config)
        except ConfigError as exc:
            parser.error(f"invalid config: {exc}")
        except (ValueError, OSError) as exc:
            parser.error(f"cannot read local .env: {exc}")
    if args.mode == "check-config":
        return check_config(config)
    try:
        report = fixture_report() if args.mode == "demo" else live_report(args.lookback_hours, args.checkpoint, config=config)
    except ValueError as exc:
        parser.error(str(exc))
    seen = None
    if args.mode == "live":
        seen = load_seen(args.state_file)
        report = annotate_report(report, seen)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    checkpoint_name = f"{report.checkpoint.code}-" if report.checkpoint else ""
    run_name = f"brief-{checkpoint_name}{report.generated_at.strftime('%Y%m%dT%H%M%SZ')}-{uuid4().hex[:8]}"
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
    collected = args.mode == "demo" or any(source.status == "ok" for source in report.sources)
    if args.email_dry_run or args.send:
        outcome = deliver(report, run_name, args.output_dir, send=args.send)
        if outcome == "error":
            return 3
        if outcome == "sent" and seen is not None:
            remember_sent(args.state_file, seen, report, run_name)
    return 0 if collected else 2


def remember_sent(state_file: str | Path, seen, report: Report, run_name: str) -> None:
    """Only items carried by a sent email are remembered; a failure here never undoes the send."""
    observations = {item.url: item.fetched_at for item in report_items(report)}
    remember_sent_urls(state_file, seen, observations, run_name, report.generated_at, observations=observations)


def remember_sent_urls(state_file: str | Path, seen, urls, run_name: str, now: datetime, *, observations=None) -> None:
    try:
        added = record_seen(state_file, seen, urls, run_name, now, observations=observations)
        print(f"Dedup: {added} new item(s) remembered as sent")
    except (OSError, StateConflict):
        print("Dedup: could not update the sent-items record; the next brief may repeat these items")


def deliver(report: Report, run_name: str, output_dir: Path, send: bool) -> str:
    """Preview or send the report email. Returns previewed, sent, skipped or error."""
    text_body = render_markdown(report)
    html_body = render_html(report)
    evidence = render_evidence_json(report)
    if not send:
        mail_from, mail_to = dry_run_addresses()
        message = build_message(report, run_name, text_body, html_body, evidence, mail_from, mail_to)
        print(f"Email preview (not sent): {write_eml(message, output_dir / f'{run_name}.eml')}")
        return "previewed"
    try:
        settings = settings_from_env()
    except MailConfigError as exc:
        print(f"Email not sent: {exc} (see .env.example)")
        return "error"
    message = build_message(report, run_name, text_body, html_body, evidence, settings.mail_from, settings.mail_to)
    result = send_message(message, settings, output_dir / f"{run_name}.sent")
    print(f"Email {result.status}: {result.detail}")
    return result.status


if __name__ == "__main__":
    raise SystemExit(main())
