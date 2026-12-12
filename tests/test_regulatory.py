import json
import unittest
import urllib.parse
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from clever_trade.__main__ import fixture_report
from clever_trade.regulatory import collect_bis_documents, relevance_tags
from clever_trade.reporting import render_evidence_json


NOW = datetime(2026, 12, 9, 15, 0, tzinfo=timezone.utc)
START = NOW - timedelta(hours=24)


def doc(title, day="2026-12-09", doc_type="Rule", abstract="", url=None):
    return {
        "title": title, "type": doc_type, "abstract": abstract, "publication_date": day,
        "document_number": "2026-00001",
        "html_url": url or f"https://www.federalregister.gov/documents/{day.replace('-', '/')}/2026-00001/{abs(hash(title))}",
    }


def payload(docs, count=None):
    return json.dumps({"count": len(docs) if count is None else count, "results": docs}).encode()


class RelevanceTests(unittest.TestCase):
    def test_keywords_are_word_bounded(self):
        self.assertEqual(relevance_tags("Additions to the Entity List"), ("keyword:entity list",))
        self.assertIn("keyword:AI", relevance_tags("Controls on AI model training"))
        self.assertEqual(relevance_tags("Maintenance of aircraft parts; certain chipsets"), ())
        self.assertEqual(relevance_tags("Advanced Semiconductors"), ("keyword:semiconductor",))

    def test_watchlist_company_mentions(self):
        tags = relevance_tags("Licenses involving Tesla, Inc.", (), {"TSLA": ("Tesla",), "AAPL": ("Apple",)})
        self.assertEqual(tags, ("mentions:TSLA",))


class CollectBisTests(unittest.TestCase):
    def test_lists_all_documents_and_marks_possibly_relevant(self):
        docs = [
            doc("Addressing Remote Access to Advanced Semiconductors"),
            doc("Order Renewing Temporary Denial of Export Privileges; Fictional Airline", doc_type="Notice"),
            doc("Proposed controls on fictional items", day="2026-12-08", doc_type="Proposed Rule", abstract="exports to China"),
        ]
        seen = {}
        def fake_fetch(url, headers, max_bytes):
            seen["query"] = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
            return payload(docs)
        news, status = collect_bis_documents(NOW, START, fake_fetch)
        self.assertEqual(status.status, "ok")
        self.assertEqual(seen["query"]["conditions[agencies][]"], ["industry-and-security-bureau"])
        self.assertEqual(seen["query"]["conditions[publication_date][gte]"], ["2026-12-08"])
        self.assertEqual(seen["query"]["conditions[publication_date][lte]"], ["2026-12-09"])
        self.assertEqual(len(news), 3)
        rule = next(item for item in news if "Semiconductors" in item.title)
        self.assertTrue(rule.title.startswith("BIS 正式规则"))
        self.assertIn("possibly relevant", rule.tags)
        self.assertIn("keyword:semiconductor", rule.tags)
        self.assertEqual((rule.category, rule.evidence_status, rule.subject), ("regulator", "official_publication", "BIS"))
        notice = next(item for item in news if "Airline" in item.title)
        self.assertNotIn("possibly relevant", notice.tags)
        proposed = next(item for item in news if item.tags[0] == "Proposed Rule")
        self.assertIn("尚未生效", proposed.title)
        self.assertIn("keyword:China", proposed.tags)
        self.assertIn("publication date only", proposed.tags)

    def test_foreign_links_and_out_of_window_dates_are_dropped(self):
        docs = [
            doc("Fictional rule", url="https://evil.example/documents/x"),
            doc("Old fictional rule", day="2026-11-01"),
        ]
        news, status = collect_bis_documents(NOW, START, lambda *_: payload(docs))
        self.assertEqual((news, status.status), ((), "ok"))

    def test_truncated_result_is_not_reported_as_complete(self):
        news, status = collect_bis_documents(NOW, START, lambda *_: payload([doc("Fictional rule")], count=150))
        self.assertEqual(len(news), 1)
        self.assertEqual(status.status, "error")
        self.assertIn("incomplete", status.detail)

    def test_broken_payload_is_error_not_empty(self):
        news, status = collect_bis_documents(NOW, START, lambda *_: b"<html>")
        self.assertEqual((news, status.status), ((), "error"))

    def test_configured_agency_and_keywords_are_used(self):
        seen = {}
        def fake_fetch(url, headers, max_bytes):
            seen["query"] = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
            return payload([doc("Fictional notice about NVIDIA licenses", doc_type="Notice")])
        news, _ = collect_bis_documents(
            NOW, START, fake_fetch, agency="fictional-agency", keywords=("license",),
            symbol_keywords={"NVDA": ("NVIDIA",)}, name="FICT",
        )
        self.assertEqual(seen["query"]["conditions[agencies][]"], ["fictional-agency"])
        self.assertTrue(news[0].title.startswith("FICT 通知"))
        self.assertIn("keyword:license", news[0].tags)
        self.assertIn("mentions:NVDA", news[0].tags)

    def test_untrusted_title_whitespace_is_collapsed(self):
        news, _ = collect_bis_documents(NOW, START, lambda *_: payload([doc("Line one\n\n## injected heading")]))
        self.assertNotIn("\n", news[0].title)

    def test_json_preserves_date_precision_and_citable_official_abstract(self):
        release = doc("Fictional export rule", abstract="Licensing applies to fictional items.")
        release.update(effective_on="2027-01-03", correction_of=[{"document_number": "2025-00001"}])
        items, status = collect_bis_documents(NOW, START, lambda *_: payload([release]))
        report = replace(fixture_report(), regulatory=items, regulatory_statuses=(status,))
        item, = json.loads(render_evidence_json(report))["regulatory"]
        self.assertEqual(item["published_at"], "2026-12-09")
        self.assertEqual(item["publication_precision"], "date")
        self.assertEqual(item["effective_on"], "2027-01-03")
        self.assertEqual(item["document_id"], "2026-00001")
        self.assertTrue(item["amendment"])
        self.assertEqual(item["excerpts"][0]["url"], item["url"])
        self.assertIn("Licensing applies", item["excerpts"][0]["text"])


if __name__ == "__main__":
    unittest.main()
