import json
import unittest
from datetime import datetime, timedelta, timezone

from clever_trade.sources import collect_feed, collect_twelve_data_quote


NOW = datetime(2026, 12, 9, 15, 2, tzinfo=timezone.utc)


class SourceTests(unittest.TestCase):
    def test_news_filters_old_and_future_items(self):
        feed = b'''<rss><channel>
            <item><title>New release</title><link>https://nvidianews.nvidia.com/news/new</link><pubDate>Wed, 09 Dec 2026 14:00:00 GMT</pubDate></item>
            <item><title>Old release</title><link>https://nvidianews.nvidia.com/news/old</link><pubDate>Mon, 07 Dec 2026 14:00:00 GMT</pubDate></item>
            <item><title>Future release</title><link>https://nvidianews.nvidia.com/news/future</link><pubDate>Thu, 10 Dec 2026 14:00:00 GMT</pubDate></item>
        </channel></rss>'''
        news, status = collect_feed(NOW, NOW - timedelta(hours=24), "https://nvidianews.nvidia.com/rss", "NVIDIA Newsroom", "https://nvidianews.nvidia.com/", "NVDA", lambda *_: feed)
        self.assertEqual(status.status, "ok")
        self.assertEqual([item.title for item in news], ["New release"])

    def test_news_failure_is_not_no_news(self):
        news, status = collect_feed(NOW, NOW - timedelta(hours=24), "https://nvidianews.nvidia.com/rss", "NVIDIA Newsroom", "https://nvidianews.nvidia.com/", "NVDA", lambda *_: b"broken")
        self.assertEqual(news, ())
        self.assertEqual(status.status, "error")

    def test_atom_feed_uses_update_time_when_no_published_and_flags_it(self):
        feed = b'''<feed xmlns="http://www.w3.org/2005/Atom">
            <entry><title>Fictional launch</title>
              <link href="https://news.example.test/2026/12/launch/"/>
              <link rel="enclosure" href="https://cdn.example.test/img.jpg"/>
              <updated>2026-12-09T10:00:00.000Z</updated></entry>
            <entry><title>Published entry</title><link href="https://news.example.test/2026/12/p/"/>
              <published>2026-12-09T09:00:00Z</published><updated>2026-12-09T12:00:00Z</updated></entry>
        </feed>'''
        news, status = collect_feed(NOW, NOW - timedelta(hours=24), "https://news.example.test/feed", "Fictional News",
                                    "https://news.example.test/", "FICT", lambda *_: feed)
        self.assertEqual(status.status, "ok")
        self.assertEqual(status.source, "Fictional News feed")
        launch, published = news
        self.assertEqual(launch.url, "https://news.example.test/2026/12/launch/")
        self.assertEqual(launch.subject, "FICT")
        self.assertIn("feed updated time; first publication may be earlier", launch.tags)
        self.assertEqual(published.published_at, datetime(2026, 12, 9, 9, 0, tzinfo=timezone.utc))
        self.assertEqual(published.tags, ())

    def test_feed_rejects_links_outside_configured_prefix(self):
        feed = b'''<rss><channel>
            <item><title>Off-site</title><link>https://news.example.test.evil.example/x</link><pubDate>Wed, 09 Dec 2026 14:00:00 GMT</pubDate></item>
            <item><title>Other path</title><link>https://news.example.test/careers/x</link><pubDate>Wed, 09 Dec 2026 14:00:00 GMT</pubDate></item>
        </channel></rss>'''
        news, status = collect_feed(NOW, NOW - timedelta(hours=24), "https://news.example.test/rss", "X",
                                    "https://news.example.test/press/", "FICT", lambda *_: feed)
        self.assertEqual((news, status.status), ((), "ok"))

    def test_unknown_feed_format_is_error(self):
        news, status = collect_feed(NOW, NOW - timedelta(hours=24), "https://x.test/", "X", "https://x.test/", "FICT",
                                    lambda *_: b"<html><body/></html>")
        self.assertEqual((news, status.status), ((), "error"))

    def test_quote_symbol_is_configurable(self):
        payload = {
            "meta": {"symbol": "TSLA", "interval": "1min", "currency": "USD", "exchange": "NASDAQ"},
            "values": [{"datetime": "2026-12-09 15:01:00", "close": "250.00", "volume": "10"}],
        }
        def fake_fetch(url, headers, max_bytes):
            self.assertIn("symbol=TSLA", url)
            return json.dumps(payload).encode()
        quote, status = collect_twelve_data_quote(NOW, "key", fake_fetch, symbol="TSLA")
        self.assertEqual((quote.symbol, status.source), ("TSLA", "Twelve Data Basic (TSLA)"))
        _, status = collect_twelve_data_quote(NOW, "key", lambda *_: json.dumps(payload).encode(), symbol="AAPL")
        self.assertEqual(status.status, "error")

    def test_missing_market_key_is_unavailable(self):
        quote, status = collect_twelve_data_quote(NOW, None)
        self.assertIsNone(quote)
        self.assertEqual(status.status, "unavailable")

    def test_minute_quote_retains_partial_volume_label_and_hides_key_from_url(self):
        payload = {
            "meta": {"symbol": "NVDA", "interval": "1min", "currency": "USD", "exchange": "NASDAQ"},
            "values": [{"datetime": "2026-12-09 15:01:00", "close": "123.45", "volume": "500"}],
        }
        def fake_fetch(url, headers, max_bytes):
            self.assertNotIn("secret-test-key", url)
            self.assertEqual(headers["Authorization"], "apikey secret-test-key")
            return json.dumps(payload).encode()
        quote, status = collect_twelve_data_quote(NOW, "secret-test-key", fake_fetch)
        self.assertEqual(status.status, "ok")
        self.assertEqual(quote.volume, 500)
        self.assertIn("NOT consolidated", quote.volume_scope)
        self.assertEqual(quote.session, "regular")

    def test_stale_minute_bar_is_not_presented_as_current(self):
        payload = {
            "meta": {"symbol": "NVDA", "interval": "1min", "currency": "USD"},
            "values": [{"datetime": "2026-12-08 15:01:00", "close": "123.45", "volume": "500"}],
        }
        quote, status = collect_twelve_data_quote(NOW, "key", lambda *_: json.dumps(payload).encode())
        self.assertIsNone(quote)
        self.assertEqual(status.status, "unavailable")

    def test_provider_error_does_not_expose_message_or_key(self):
        payload = {"status": "error", "code": 429, "message": "secret-test-key"}
        quote, status = collect_twelve_data_quote(NOW, "secret-test-key", lambda *_: json.dumps(payload).encode())
        self.assertIsNone(quote)
        self.assertNotIn("secret-test-key", status.detail)

    def test_malformed_provider_metadata_degrades_to_error(self):
        payload = {"meta": [], "values": [{"datetime": "2026-12-09 15:01:00", "close": "123.45"}]}
        quote, status = collect_twelve_data_quote(NOW, "key", lambda *_: json.dumps(payload).encode())
        self.assertIsNone(quote)
        self.assertEqual(status.status, "error")


if __name__ == "__main__":
    unittest.main()
