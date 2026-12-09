import unittest
from datetime import datetime, timezone
from decimal import Decimal

from clever_trade.models import NewsItem, Quote, Report, SourceResult, SymbolSection


NOW = datetime(2026, 12, 9, 15, 0, tzinfo=timezone.utc)


class ModelTests(unittest.TestCase):
    def test_quote_rejects_naive_time_and_negative_volume(self):
        values = dict(
            symbol="NVDA", venue="NASDAQ", currency="USD", session="regular",
            source="fixture", source_url="https://example.test/quote",
            bar_start=NOW, fetched_at=NOW, price=Decimal("100"),
            volume=10, volume_scope="partial", volume_interval="1m",
        )
        with self.assertRaises(ValueError):
            Quote(**(values | {"bar_start": datetime(2026, 12, 9)}))
        with self.assertRaises(ValueError):
            Quote(**(values | {"volume": -1}))

    def test_news_requires_provenance(self):
        with self.assertRaises(ValueError):
            NewsItem("title", "http://example.test", "publisher", NOW, NOW, "publisher_claim")

    def test_news_defaults_keep_existing_callers_compatible(self):
        item = NewsItem("title", "https://example.test/a", "publisher", NOW, NOW, "publisher_claim")
        self.assertEqual((item.category, item.subject, item.tags), ("company_release", "", ()))

    def test_news_rejects_mutable_tags(self):
        with self.assertRaises(ValueError):
            NewsItem("t", "https://example.test/a", "p", NOW, NOW, "filing_metadata", "sec_filing", "NVDA", ["8-K"])

    def test_report_rejects_future_lookback(self):
        source = SourceResult("fixture", "ok", "loaded", NOW)
        with self.assertRaises(ValueError):
            Report(NOW, datetime(2026, 12, 10, tzinfo=timezone.utc), "fixed", (), (), (source,))

    def test_report_rejects_duplicate_symbol_sections(self):
        source = SourceResult("fixture", "ok", "loaded", NOW)
        section = SymbolSection("NVDA", "NVIDIA", "XNAS", None, source, (), (), (), None)
        with self.assertRaises(ValueError):
            Report(NOW, NOW, "fixed", (section, section), (), ())
        self.assertEqual(section.sources, (source,))


if __name__ == "__main__":
    unittest.main()
