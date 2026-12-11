import json
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from clever_trade.__main__ import fixture_report, main
from dataclasses import replace

from clever_trade.models import SourceResult
from clever_trade.reporting import render_evidence_json, render_markdown


class ReportingTests(unittest.TestCase):
    def test_demo_cannot_be_mistaken_for_live_data(self):
        markdown = render_markdown(fixture_report())
        self.assertIn("演示数据", markdown)
        self.assertIn("虚构", markdown)
        self.assertIn("not a market-wide figure", markdown)

    def test_failed_news_is_not_described_as_no_news(self):
        report = fixture_report()
        error = SourceResult("Fictional feed", "error", "network error", report.generated_at)
        section = replace(report.sections[0], releases=(), release_statuses=(error,), filings=(), filing_status=error)
        markdown = render_markdown(replace(report, sections=(section,), regulatory=(), regulatory_statuses=(error,)))
        self.assertIn("官方新闻源未成功检查（Fictional feed），无法判断是否有新增信息", markdown)
        self.assertIn("SEC EDGAR未成功检查", markdown)
        self.assertIn("监管来源未成功检查", markdown)
        self.assertNotIn("未发现新条目", markdown)
        self.assertIn("| DEMO | Fictional Demo Corp | 100.00 USD | -1.96% | 弱 2.46（DEMOIDX） | 检查失败 | 检查失败 |", markdown)

    def test_partial_failure_and_success_are_distinguished(self):
        report = fixture_report()
        ok = SourceResult("Feed A", "ok", "checked", report.generated_at)
        bad = SourceResult("Feed B", "error", "HTTP 500", report.generated_at)
        section = replace(report.sections[0], releases=(), release_statuses=(ok, bad))
        markdown = render_markdown(replace(report, sections=(section,)))
        self.assertIn("部分来源检查失败（Feed B）", markdown)
        section = replace(report.sections[0], releases=(), release_statuses=(ok,))
        self.assertIn("本轮成功检查官方新闻源；窗口内未发现新条目", render_markdown(replace(report, sections=(section,))))

    def test_unconfigured_sources_are_explained_not_hidden(self):
        markdown = render_markdown(fixture_report())
        self.assertIn("## DEMOX · Fictional Xetra AG（主市场 XETR）", markdown)
        self.assertIn("未配置可用的官方新闻 RSS", markdown)
        self.assertIn("该公司不在 SEC 申报", markdown)
        self.assertIn("⚑ 可能相关（关键词：semiconductor）", markdown)

    def test_untrusted_titles_cannot_inject_markdown(self):
        report = fixture_report()
        evil = replace(report.sections[0].releases[0], title="[click](https://evil.example) <img src=x> **bold**")
        section = replace(report.sections[0], releases=(evil,))
        markdown = render_markdown(replace(report, sections=(section,)))
        self.assertIn(r"\[click\]\(https://evil.example\) \<img src=x\> \*\*bold\*\*", markdown)

    def test_evidence_has_machine_readable_timestamps_and_decimal(self):
        data = json.loads(render_evidence_json(fixture_report()))
        self.assertEqual(data["sections"][0]["quote"]["price"], "100.00")
        self.assertIn("+00:00", data["sections"][0]["quote"]["last_update"])
        self.assertEqual(data["sections"][0]["quote"]["previous_close"], "102.00")
        self.assertEqual(data["sections"][0]["filings"][0]["tags"], ["8-K", "8-K 8.01"])

    def test_quote_shows_change_gap_and_ranges(self):
        markdown = render_markdown(fixture_report())
        self.assertIn("价格：100.00 USD，较昨收 -1.96%（美股交易中）", markdown)
        self.assertIn("昨收 102.00；开盘 101.00（开盘跳空 -0.98%）；日内区间 99.50–101.50；52 周区间 60.00–140.00", markdown)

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
