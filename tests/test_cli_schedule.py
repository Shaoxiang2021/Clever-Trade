import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date, timedelta
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from clever_trade.__main__ import fixture_report, live_report, main
from clever_trade.models import SourceResult
from clever_trade.reporting import render_evidence_json, render_markdown
from clever_trade.schedule import plan_checkpoints


class ScheduleCliTests(unittest.TestCase):
    def test_plan_mode_does_not_fetch_or_write_report(self):
        with tempfile.TemporaryDirectory() as output_dir:
            output = StringIO()
            with patch("clever_trade.__main__.collect_feed") as news_fetch, redirect_stdout(output):
                result = main(["--mode", "plan", "--date", "2026-03-16", "--output-dir", output_dir])
            self.assertEqual(result, 0)
            self.assertIn("09:30 CET", output.getvalue())
            self.assertIn("14:00 CET", output.getvalue())
            self.assertIn("15:00 CET", output.getvalue())
            self.assertEqual(list(Path(output_dir).iterdir()), [])
            news_fetch.assert_not_called()

    def test_plan_mode_reports_independent_holidays(self):
        output = StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(["--mode", "plan", "--date", "2026-11-26"]), 0)
        self.assertIn("Nasdaq：休市", output.getvalue())
        self.assertIn("Xetra 常规开盘后", output.getvalue())

    def test_out_of_window_run_refuses_label_before_fetch(self):
        planned = plan_checkpoints(date(2026, 12, 9))[1]
        with patch("clever_trade.__main__.collect_feed") as news_fetch:
            with self.assertRaisesRegex(ValueError, "outside the 5-minute"):
                live_report(24, planned.code, planned.scheduled_at + timedelta(minutes=6))
            news_fetch.assert_not_called()

    def test_valid_checkpoint_is_in_report_and_evidence(self):
        planned = plan_checkpoints(date(2026, 12, 9))[1]
        now = planned.scheduled_at + timedelta(minutes=1)
        ok = SourceResult("fixture", "ok", "checked", now)
        with patch("clever_trade.__main__.collect_feed", return_value=((), ok)), \
                patch("clever_trade.__main__.collect_sec_filings", return_value=((), ok)), \
                patch("clever_trade.__main__.collect_bis_documents", return_value=((), ok)), \
                patch("clever_trade.__main__.collect_twelve_data_quote", return_value=(None, SourceResult("Twelve Data Basic", "unavailable", "no bar", now))):
            report = live_report(24, planned.code, now)
        self.assertEqual(report.checkpoint, planned)
        markdown = render_markdown(report)
        self.assertIn("美股开盘前", markdown)
        self.assertIn("实际启动", markdown)
        self.assertIn("运行开始时间（采集前取时）", markdown)
        self.assertIn("免费行情不含盘前数据", markdown)
        evidence = json.loads(render_evidence_json(report))
        self.assertEqual(evidence["checkpoint"]["session_date"], "2026-12-09")
        self.assertEqual(evidence["checkpoint"]["code"], "us_before_open")

    def test_unmarked_demo_is_explicit(self):
        report = fixture_report()
        self.assertIn("未标记为三个预设时间点", render_markdown(report))
        self.assertIsNone(json.loads(render_evidence_json(report))["checkpoint"])

    def test_invalid_cli_combinations_fail(self):
        for args in (
            ["--mode", "demo", "--checkpoint", "us_before_open"],
            ["--mode", "live", "--date", "2026-12-09"],
            ["--mode", "plan", "--date", "not-a-date"],
        ):
            with self.subTest(args=args), redirect_stderr(StringIO()):
                with self.assertRaises(SystemExit) as failure:
                    main(args)
                self.assertEqual(failure.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
