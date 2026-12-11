from datetime import datetime, timedelta, timezone
from unittest import TestCase
from unittest.mock import patch

from clever_trade.__main__ import _collect_section
from clever_trade.config import load_config
from clever_trade.earnings import enrich_earnings
from clever_trade.models import NewsItem, SourceResult

NOW = datetime(2024, 8, 28, 21, tzinfo=timezone.utc)
ROOT = "https://www.sec.gov/Archives/edgar/data/1045810/000104581024000262/"
TITLE = "NVIDIA Announces Financial Results for Second Quarter Fiscal 2025"
EXHIBIT = f"""
    <h1>{TITLE}</h1>
    <h2>Q2 Fiscal 2025 Summary</h2><table>
    <tr><td>GAAP</td></tr><tr><td>($ in millions)</td><td>Q2 FY25</td></tr>
    <tr><td>Revenue</td><td>$</td><td>30,040</td></tr></table>
    <h2>Outlook</h2><p>NVIDIA's outlook for the third quarter of fiscal 2025 is as follows:</p>
    <li>Revenue is expected to be $32.5 billion, plus or minus 2%.</li>
""".encode()


def news(title=TITLE, url=ROOT + "nvda-20240828.htm", tags=("8-K 2.02",)):
    return NewsItem(title, url, "fixture", NOW - timedelta(minutes=10), NOW,
                    "filing_metadata", subject="NVDA", tags=tags)


class EarningsTests(TestCase):
    def test_reads_exhibit_and_links_only_matching_release(self):
        def fetch(url, headers, limit):
            self.assertIn("User-Agent", headers)
            return {
                ROOT + "nvda-20240828.htm": (
                    b'<table><tr><td>99.1</td><td><a href="q2fy25pr.htm">Press Release</a></td></tr></table>'
                ),
                ROOT + "q2fy25pr.htm": EXHIBIT,
            }[url]

        official = news(url="https://nvidianews.nvidia.com/news/example")
        unrelated = news(title=TITLE + " conference call")
        filings, releases = enrich_earnings((news(),), (official, unrelated), "local", fetch)
        result, = filings
        self.assertEqual(result.body_status, "excerpt")
        self.assertEqual(result.event_id, releases[0].event_id)
        self.assertIsNone(releases[1].event_id)
        self.assertEqual(len(result.excerpts), 3)
        self.assertTrue(all(excerpt.url == ROOT + "q2fy25pr.htm" for excerpt in result.excerpts))
        self.assertIn("30,040", result.excerpts[1].text)
        self.assertTrue(result.excerpts[2].text.endswith("$32.5 billion, plus or minus 2%."))

    def test_invalid_exhibit_preserves_metadata_without_a_second_request(self):
        calls = []

        def fetch(url, *_):
            calls.append(url)
            return b'<a href="https://external.example/file.htm">99.1</a>'

        filings, _ = enrich_earnings((news(),), (), "local", fetch)
        self.assertEqual(calls, [news().url])
        self.assertEqual(filings[0].body_status, "unavailable")
        self.assertEqual(filings[0].url, news().url)

    def test_report_collects_eligible_excerpts(self):
        watch = next(item for item in load_config().watch if item.symbol == "NVDA")
        status = SourceResult("fixture", "ok", "", NOW)
        with patch("clever_trade.__main__.collect_feed", return_value=((), status)), \
             patch("clever_trade.__main__.collect_twelve_data_quote", return_value=(None, status)), \
             patch("clever_trade.__main__.collect_sec_filings", return_value=((news(),), status)), \
             patch("clever_trade.__main__.enrich_earnings", return_value=((news(),), ())) as enrich:
            section = _collect_section(watch, NOW, NOW - timedelta(days=1), "local", None)
        enrich.assert_called_once_with((news(),), [], "local")
        self.assertEqual(section.filings, (news(),))
