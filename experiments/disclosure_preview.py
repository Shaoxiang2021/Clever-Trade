"""Render review artifacts from captured public sources without network requests."""

from __future__ import annotations

import argparse
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from clever_trade import __main__ as cli
from clever_trade.config import load_config
from clever_trade.earnings import enrich_earnings
from clever_trade.filings import collect_sec_filings
from clever_trade.models import SourceResult
from clever_trade.regulatory import collect_bis_documents
from clever_trade.reporting import render_evidence_json, render_markdown
from clever_trade.revenue import compare_earnings_revenue


SEC_SAMPLE_FILES = {
    "nvda-20240828.htm": "nvda-main",
    "q2fy25pr.htm": "nvda-exhibit",
    "nvda-20240522.htm": "nvda-prior-main",
    "q1fy25pr.htm": "nvda-prior-exhibit",
}


def replay(samples: Path, now: datetime, *, bis_window: bool):
    def sec_fetch(url, headers, max_bytes):
        if "/companyfacts/" in url and url.endswith("/CIK0001045810.json"):
            name = "nvda-facts"
        elif "/submissions/" in url and url.endswith("/CIK0001045810.json"):
            name = "nvda-submissions"
        else:
            name = SEC_SAMPLE_FILES.get(url.rsplit("/", 1)[-1])
        if name is None:
            raise OSError("historical source not captured")
        return (samples / name).read_bytes()

    def feed_unavailable(now, start, url, publisher, prefix, subject):
        return (), SourceResult(publisher, "unavailable", "没有该历史窗口的快照", now)

    def bis(now, start, **kwargs):
        if not bis_window:
            return (), SourceResult("Federal Register (BIS)", "unavailable", "没有该历史窗口的快照", now)
        return collect_bis_documents(now, start, fetch=lambda *_: (samples / "bis-api").read_bytes(), **kwargs)

    loaded = load_config()
    watch = tuple(replace(item, quote_symbol=None) for item in loaded.watch
                  if item.symbol in {"NVDA", "TSLA", "AAPL", "SIE"})
    config = replace(loaded, watch=watch, benchmarks=())
    with patch.object(cli, "user_agent_from_env", return_value="offline@example.invalid"), \
         patch.object(cli, "collect_feed", side_effect=feed_unavailable), \
         patch.object(cli, "collect_sec_filings", side_effect=lambda *args: collect_sec_filings(*args, fetch=sec_fetch)), \
         patch.object(cli, "enrich_earnings", side_effect=lambda *args: enrich_earnings(*args, fetch=sec_fetch)), \
         patch.object(cli, "compare_earnings_revenue", side_effect=lambda *args: compare_earnings_revenue(*args, fetch=sec_fetch)), \
         patch.object(cli, "collect_bis_documents", side_effect=bis):
        report = cli.live_report(72 if bis_window else 24, now=now, config=config)
    return replace(
        report, lookback_basis="离线历史重建。源材料按历史窗口筛选，采集时间为模拟截止点。",
        dedup_note="没有对应历史发送状态，无法判断此前是否已报告。",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("reports/disclosure-evidence-preview"))
    args = parser.parse_args()
    output = args.output_dir
    samples = output / "samples"
    for filename in (*SEC_SAMPLE_FILES.values(), "nvda-facts", "nvda-submissions", "bis-api"):
        if not (samples / filename).is_file():
            parser.error(f"missing captured source: {samples / filename}")

    for name, date, bis_window in (
        ("nvda-2024-08-28", datetime(2024, 8, 28, 21, tzinfo=timezone.utc), False),
        ("bis-2024-12-04", datetime(2024, 12, 4, 21, tzinfo=timezone.utc), True),
    ):
        report = replay(samples, date, bis_window=bis_window)
        (output / f"{name}.md").write_text(render_markdown(report), encoding="utf-8")
        (output / f"{name}.json").write_text(render_evidence_json(report), encoding="utf-8")
        cli.deliver(report, name, output, send=False)


if __name__ == "__main__":
    main()
