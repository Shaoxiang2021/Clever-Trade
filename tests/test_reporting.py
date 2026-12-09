import json
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from clever_trade.__main__ import fixture_report, main
from clever_trade.models import Report, SourceResult
from clever_trade.reporting import render_evidence_json, render_markdown


class ReportingTests(unittest.TestCase):
    def test_demo_cannot_be_mistaken_for_live_data(self):
        markdown = render_markdown(fixture_report())
        self.assertIn("演示数据", markdown)
        self.assertIn("虚构", markdown)
        self.assertIn("not a market-wide figure", markdown)

    def test_failed_news_is_not_described_as_no_news(self):
        report = fixture_report()
        failed = Report(report.symbol, report.generated_at, report.lookback_start, None, (), (
            SourceResult("NVIDIA Newsroom RSS", "error", "network error", report.generated_at),
        ))
        markdown = render_markdown(failed)
        self.assertIn("无法判断是否有新增新闻", markdown)
        self.assertNotIn("未发现新条目", markdown)

    def test_evidence_has_machine_readable_timestamps_and_decimal(self):
        data = json.loads(render_evidence_json(fixture_report()))
        self.assertEqual(data["quote"]["price"], "100.00")
        self.assertIn("+00:00", data["quote"]["bar_start"])

    def test_cli_writes_new_files_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as output_dir:
            with redirect_stdout(StringIO()):
                self.assertEqual(main(["--mode", "demo", "--output-dir", output_dir]), 0)
                self.assertEqual(main(["--mode", "demo", "--output-dir", output_dir]), 0)
            reports = list(Path(output_dir).glob("*.md"))
            evidence = list(Path(output_dir).glob("*.json"))
            self.assertEqual(len(reports), 2)
            self.assertEqual(len(evidence), 2)


if __name__ == "__main__":
    unittest.main()
