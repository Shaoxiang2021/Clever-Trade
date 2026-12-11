import unittest
from dataclasses import replace
from datetime import timedelta

from clever_trade.__main__ import fixture_report
from clever_trade.delivery import subject_for
from clever_trade.reporting import render_html, render_markdown
from clever_trade.state import SeenEntry, SeenState, annotate_report, report_urls


def seen_all(report, hours_ago=5):
    when = report.generated_at - timedelta(hours=hours_ago)
    return SeenState({url: SeenEntry(when, "brief-earlier") for url in report_urls(report)})


class DedupRenderTests(unittest.TestCase):
    def test_annotation_flags_but_never_removes(self):
        report = fixture_report()
        annotated = annotate_report(report, seen_all(report))
        self.assertEqual(report_urls(annotated), report_urls(report))
        filing = annotated.sections[0].filings[0]
        self.assertEqual(filing.previously_reported_run, "brief-earlier")
        self.assertEqual(annotated.dedup_note, "")

    def test_only_old_items_are_folded_with_first_report_time(self):
        report = fixture_report()
        filing_url = report.sections[0].filings[0].url
        annotated = annotate_report(report, SeenState({filing_url: SeenEntry(report.generated_at - timedelta(hours=5), "r")}))
        markdown = render_markdown(annotated)
        self.assertIn("本轮成功检查SEC EDGAR；没有新条目，此前已报告 1 条见下。", markdown)
        self.assertIn("此前已报告 1 条（已在之前的邮件中发送过）：", markdown)
        self.assertIn("首次报告 2026-12-09 11:02:00 CET", markdown)
        self.assertIn("| DEMO | Fictional Demo Corp | 100.00 USD | -1.96% | 弱 2.46（DEMOIDX） | 1 条 | 1 条（新 0） |", markdown)
        self.assertIn("- 演示公告（虚构）", markdown)
        html = render_html(annotated)
        self.assertIn('<ul class="muted">', html)
        self.assertIn("没有新条目，此前已报告 1 条见下", html)

    def test_subject_counts_new_items_only(self):
        report = fixture_report()
        subject = subject_for(annotate_report(report, seen_all(report)))
        self.assertIn("新公告 0 · 新 SEC 0 · 新监管可能相关 0", subject)

    def test_regulatory_old_items_drop_out_of_relevant_count(self):
        report = fixture_report()
        annotated = annotate_report(report, seen_all(report))
        markdown = render_markdown(annotated)
        self.assertIn("监管文件：1 条（新 0），其中新的可能相关 0 条。", markdown)
        self.assertNotIn("⚑ 可能相关（关键词", markdown)

    def test_unavailable_memory_is_announced_and_everything_is_new(self):
        report = fixture_report()
        annotated = annotate_report(report, SeenState({}, False, "去重记录无法读取，本次全部按新条目处理"))
        self.assertIn("⚠ 去重记录无法读取，本次全部按新条目处理。", render_markdown(annotated))
        self.assertIn("⚠ 去重记录无法读取", render_html(annotated))
        self.assertIn("新 SEC 1", subject_for(annotated))


if __name__ == "__main__":
    unittest.main()
