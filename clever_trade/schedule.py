"""Local, exchange-calendar-based planning for the three report checkpoints."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import exchange_calendars as xcals

from clever_trade.models import Checkpoint, require_aware


BERLIN = ZoneInfo("Europe/Berlin")
NEW_YORK = ZoneInfo("America/New_York")
XETRA_CALENDAR_URL = "https://cashmarket.deutsche-boerse.com/cash-en/trading/trading-calendar-and-trading-hours"
NASDAQ_CALENDAR_URL = "https://www.nasdaq.com/market-activity/stock-market-holiday-schedule"
CHECKPOINT_LABELS = {
    "xetra_after_open": "Xetra 常规开盘后 30 分钟",
    "us_before_open": "Nasdaq 美股常规开盘前 30 分钟",
    "us_after_open": "Nasdaq 美股常规开盘后 30 分钟",
}


def plan_checkpoints(day: date) -> tuple[Checkpoint, ...]:
    """Plan checkpoints for one Berlin calendar date, omitting closed markets."""
    if isinstance(day, datetime) or not isinstance(day, date):
        raise ValueError("day must be a date without a time")

    checkpoints: list[Checkpoint] = []
    specifications = (
        ("XETR", "XETR", BERLIN, time(17, 30), XETRA_CALENDAR_URL),
        # exchange_calendars aliases XNAS to XNYS; both use the same US equity
        # regular-session calendar here. Nasdaq notices remain authoritative.
        ("XNAS", "NASDAQ", NEW_YORK, time(16), NASDAQ_CALENDAR_URL),
    )
    for calendar_name, market, market_tz, regular_close, source_url in specifications:
        calendar = xcals.get_calendar(
            calendar_name,
            start=(day - timedelta(days=7)).isoformat(),
            end=(day + timedelta(days=7)).isoformat(),
        )
        if not calendar.is_session(day.isoformat()):
            continue
        open_at = calendar.session_open(day.isoformat()).to_pydatetime()
        close_at = calendar.session_close(day.isoformat()).to_pydatetime()
        early_close = close_at.astimezone(market_tz).time() < regular_close
        if market == "XETR":
            entries = (("xetra_after_open", open_at + timedelta(minutes=30)),)
        else:
            entries = (
                ("us_before_open", open_at - timedelta(minutes=30)),
                ("us_after_open", open_at + timedelta(minutes=30)),
            )
        for code, scheduled_at in entries:
            if scheduled_at >= close_at:
                continue
            checkpoints.append(Checkpoint(
                code=code,
                market=market,
                session_date=day,
                scheduled_at=scheduled_at,
                session_open=open_at,
                session_close=close_at,
                early_close=early_close,
                calendar_source=source_url,
            ))
    return tuple(sorted(checkpoints, key=lambda checkpoint: checkpoint.scheduled_at))


def resolve_checkpoint(code: str, now: datetime, tolerance: timedelta = timedelta(minutes=5)) -> Checkpoint:
    """Only label a live run as a checkpoint if it occurs near that checkpoint."""
    require_aware(now)
    if code not in CHECKPOINT_LABELS:
        raise ValueError(f"unknown checkpoint: {code}")
    if tolerance < timedelta(0):
        raise ValueError("tolerance must not be negative")
    day = now.astimezone(BERLIN).date()
    checkpoint = next((item for item in plan_checkpoints(day) if item.code == code), None)
    if checkpoint is None:
        raise ValueError(f"{code} is not scheduled on {day.isoformat()} (market closed)")
    if abs(now - checkpoint.scheduled_at) > tolerance:
        planned = checkpoint.scheduled_at.astimezone(BERLIN).strftime("%Y-%m-%d %H:%M %Z")
        raise ValueError(f"{code} is outside the 5-minute run window; scheduled {planned}")
    return checkpoint


MAX_AUTO_LOOKBACK = timedelta(hours=168)


def auto_lookback_start(now: datetime) -> tuple[datetime, str]:
    """Start of the news window: the previous Nasdaq session's last checkpoint (open + 30 min).

    Without stored state this is the last time an earlier day's report could have run,
    so consecutive trading days leave no uncovered gap. Weekends and holidays widen the
    window automatically; it is capped at 168 hours.
    """
    require_aware(now)
    today = now.astimezone(NEW_YORK).date()
    calendar = xcals.get_calendar(
        "XNAS",
        start=(today - timedelta(days=14)).isoformat(),
        end=(today + timedelta(days=1)).isoformat(),
    )
    previous = [session for session in calendar.sessions if session.date() < today]
    if not previous:
        raise ValueError("no previous Nasdaq session in calendar range")
    session = previous[-1]
    start = calendar.session_open(session).to_pydatetime() + timedelta(minutes=30)
    basis = f"上一美股交易日 {session.date().isoformat()} 开盘后 30 分钟（前一交易日最后一次报告时间）"
    if now - start > MAX_AUTO_LOOKBACK:
        return now - MAX_AUTO_LOOKBACK, basis + "；超过 168 小时，已截断"
    return start, basis
