import unittest
from datetime import datetime, timezone
from decimal import Decimal

from clever_trade.models import NewsItem, Quote, Report, SourceResult, SymbolSection


NOW = datetime(2026, 12, 9, 15, 0, tzinfo=timezone.utc)


class ModelTests(unittest.TestCase):
    def quote(self, **changes):
        values = dict(
            symbol="NVDA", venue="NASDAQ", currency="USD", session="open",
            source="fixture", source_url="https://example.test/quote",
            last_update=NOW, fetched_at=NOW, price=Decimal("99"), previous_close=Decimal("100"),
            open=Decimal("102"), day_high=None, day_low=None, week52_low=None, week52_high=None,
            volume=10, volume_scope="partial",
        )
        return Quote(**(values | changes))

    def test_quote_rejects_naive_time_negative_volume_and_zero_price(self):
        with self.assertRaises(ValueError):
            self.quote(last_update=datetime(2026, 12, 9))
        with self.assertRaises(ValueError):
            self.quote(volume=-1)
        with self.assertRaises(ValueError):
            self.quote(previous_close=Decimal("0"))

    def test_quote_computes_change_and_gap_from_previous_close(self):
        quote = self.quote()
        self.assertEqual((quote.change_pct, quote.gap_pct), (Decimal("-1.00"), Decimal("2.00")))
        self.assertIsNone(self.quote(previous_close=None).change_pct)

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
