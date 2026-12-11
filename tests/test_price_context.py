import unittest
from dataclasses import replace
from decimal import Decimal

from clever_trade.__main__ import fixture_report
from clever_trade.models import SourceResult
from clever_trade.reporting import render_html, render_markdown


def with_market_quote(report, **changes):
    market = report.market[0]
    return replace(report, market=(replace(market, quote=replace(market.quote, **changes) if market.quote else None),))


class PriceContextTests(unittest.TestCase):
    def test_relative_strength_in_overview_and_section(self):
        markdown = render_markdown(fixture_report())
        self.assertIn("| DEMO | Fictional Demo Corp | 100.00 USD | -1.96% | 弱 2.46（DEMOIDX） |", markdown)
        self.assertIn("相对基准：比虚构指数（DEMOIDX）弱 2.46 个百分点（DEMO -1.96%，DEMOIDX +0.50%）。", markdown)
        self.assertIn("- 虚构指数（DEMOIDX）：201.00，较昨收 +0.50%（交易中）", markdown)
        self.assertIn("不构成交易信号", markdown)

    def test_open_versus_closed_is_not_comparable(self):
        markdown = render_markdown(with_market_quote(fixture_report(), session="closed"))
        self.assertIn("| 不可比 |", markdown)
        self.assertIn("相对基准 DEMOIDX：不可比", markdown)
        self.assertIn("已收盘，上一交易时段数据", markdown)

    def test_missing_benchmark_quote_is_not_comparable_and_explained(self):
        report = fixture_report()
        failed = replace(report.market[0], quote=None, status=SourceResult("Twelve Data Basic (DEMOIDX)", "error", "HTTP 429", report.generated_at))
        markdown = render_markdown(replace(report, market=(failed,)))
        self.assertIn("虚构指数（DEMOIDX）：不可用（HTTP 429）", markdown)
        self.assertIn("| 不可比 |", markdown)

    def test_unset_benchmark_and_equal_moves(self):
        report = fixture_report()
        self.assertIn("| DEMOX | Fictional Xetra AG | 不可用 | 不可用 | 未设置 |", render_markdown(report))
        even = with_market_quote(report, price=Decimal("196.08"), previous_close=Decimal("200.00"))
        self.assertIn("持平（DEMOIDX）", render_markdown(even))

    def test_html_has_new_columns_and_market_list(self):
        html = render_html(fixture_report())
        self.assertIn("<th>较昨收</th><th>相对基准</th>", html)
        self.assertIn("<li>虚构指数（DEMOIDX）：201.00，较昨收 +0.50%（交易中）</li>", html)
        self.assertIn("相对基准：比虚构指数（DEMOIDX）弱 2.46 个百分点", html)


if __name__ == "__main__":
    unittest.main()
