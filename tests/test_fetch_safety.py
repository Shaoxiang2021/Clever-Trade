import unittest
import urllib.request
from datetime import datetime, timedelta, timezone

from clever_trade.sources import _HttpsOnlyRedirects, collect_feed, http_get


NOW = datetime(2026, 12, 11, 15, 0, tzinfo=timezone.utc)

BILLION_LAUGHS = b"""<?xml version="1.0"?>
<!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;">
<!ENTITY lol3 "&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;">]>
<rss><channel><item><title>&lol3;</title><link>https://example.test/a</link>
<pubDate>Fri, 11 Dec 2026 14:00:00 GMT</pubDate></item></channel></rss>"""

EXTERNAL_ENTITY = b"""<?xml version="1.0"?>
<!DOCTYPE rss [<!ENTITY x SYSTEM "file:///etc/passwd">]>
<rss><channel><item><title>&x;</title><link>https://example.test/a</link>
<pubDate>Fri, 11 Dec 2026 14:00:00 GMT</pubDate></item></channel></rss>"""


class FetchSafetyTests(unittest.TestCase):
    def test_hostile_xml_is_rejected_as_a_source_error(self):
        for payload in (BILLION_LAUGHS, EXTERNAL_ENTITY):
            with self.subTest(payload=payload[40:70]):
                items, status = collect_feed(NOW, NOW - timedelta(days=1), "https://example.test/feed", "Test", "https://example.test/",
                                             "TEST", lambda *_: payload)
                self.assertEqual(items, ())
                self.assertEqual(status.status, "error")

    def test_only_https_urls_are_fetched(self):
        for url in ("file:///etc/passwd", "http://example.test/feed", "ftp://example.test/x", "example.test/feed"):
            with self.subTest(url=url):
                with self.assertRaisesRegex(ValueError, "only https"):
                    http_get(url, {}, 1000)

    def test_redirects_to_non_https_are_refused(self):
        handler = _HttpsOnlyRedirects()
        request = urllib.request.Request("https://example.test/feed")
        for target in ("http://example.test/feed", "file:///etc/passwd"):
            with self.subTest(target=target):
                with self.assertRaisesRegex(ValueError, "non-https"):
                    handler.redirect_request(request, None, 302, "Found", {}, target)
        self.assertIsNotNone(handler.redirect_request(request, None, 302, "Found", {}, "https://example.test/other"))


if __name__ == "__main__":
    unittest.main()
