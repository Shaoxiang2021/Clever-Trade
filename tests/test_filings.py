import json
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from unittest import mock

from clever_trade.filings import collect_sec_filings, form_label, item_labels, user_agent_from_env


NOW = datetime(2026, 12, 9, 15, 0, tzinfo=timezone.utc)
START = NOW - timedelta(hours=24)
UA = "Clever-Trade test contact@example.test"


def submissions(rows, cik="0001045810"):
    keys = ("form", "accessionNumber", "acceptanceDateTime", "items", "primaryDocument")
    return json.dumps({
        "cik": cik, "name": "FICTIONAL TEST CO",
        "filings": {"recent": {key: [row[i] for row in rows] for i, key in enumerate(keys)}},
    }).encode()


class FilingLabelTests(unittest.TestCase):
    def test_form_labels_cover_amendments_and_prospectus_variants(self):
        self.assertEqual(form_label("8-K"), "重大事件报告")
        self.assertEqual(form_label("4/A"), "内部人持股变动申报（修正）")
        self.assertEqual(form_label("424B5"), "发行说明书补充")
        self.assertIsNone(form_label("13F-HR"))

    def test_item_labels_ignore_malformed_codes_and_flag_unknown(self):
        self.assertEqual(
            item_labels("2.02, 9.01,bogus,6.99"),
            (("2.02", "经营业绩与财务状况（财报）"), ("9.01", "财务报表与附件"), ("6.99", "未映射的事项")),
        )

    def test_user_agent_requires_contact(self):
        with mock.patch.dict("os.environ", {"SEC_USER_AGENT": "no contact"}):
            self.assertIsNone(user_agent_from_env())
        with mock.patch.dict("os.environ", {"SEC_USER_AGENT": "app a@b.test\r\nX: y"}):
            self.assertIsNone(user_agent_from_env())
        with mock.patch.dict("os.environ", {"SEC_USER_AGENT": UA}):
            self.assertEqual(user_agent_from_env(), UA)


class CollectSecFilingsTests(unittest.TestCase):
    def test_filters_window_and_untracked_forms_and_labels_items(self):
        rows = [
            ("8-K", "0001045810-26-000090", "2026-12-09T13:57:54.000Z", "5.02,9.01", "fixture-8k.htm"),
            ("13F-HR", "0001045810-26-000091", "2026-12-09T12:00:00.000Z", "", "x.xml"),
            ("4", "0001197647-26-000015", "2026-12-08T21:32:58.000Z", "", "xslF345X06/form4.xml"),
            ("10-Q", "0001045810-26-000080", "2026-12-07T21:00:00.000Z", "", "old.htm"),
            ("8-K", "0001045810-26-000099", "2026-12-10T21:00:00.000Z", "8.01", "future.htm"),
        ]
        seen = {}
        def fake_fetch(url, headers, max_bytes):
            seen.update(url=url, headers=headers)
            return submissions(rows)
        news, status = collect_sec_filings(NOW, START, UA, fetch=fake_fetch)
        self.assertEqual(status.status, "ok")
        self.assertEqual(seen["url"], "https://data.sec.gov/submissions/CIK0001045810.json")
        self.assertEqual(seen["headers"]["User-Agent"], UA)
        self.assertEqual([item.tags[0] for item in news], ["8-K", "4"])
        eight_k = news[0]
        self.assertIn("5.02 董事或高管变动", eight_k.title)
        self.assertEqual(eight_k.tags, ("8-K", "8-K 5.02", "8-K 9.01"))
        self.assertEqual(eight_k.url, "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000090/fixture-8k.htm")
        self.assertEqual((eight_k.category, eight_k.evidence_status, eight_k.subject), ("sec_filing", "filing_metadata", "NVDA"))
        self.assertEqual(news[1].url, "https://www.sec.gov/Archives/edgar/data/1045810/000119764726000015/xslF345X06/form4.xml")

    def test_unsafe_document_path_falls_back_to_filing_folder(self):
        rows = [("8-K", "0001045810-26-000090", "2026-12-09T13:57:54.000Z", "8.01", "../../evil.htm")]
        news, _ = collect_sec_filings(NOW, START, UA, fetch=lambda *_: submissions(rows))
        self.assertEqual(news[0].url, "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000090/")

    def test_malformed_accession_is_skipped(self):
        rows = [("8-K", "javascript:alert(1)", "2026-12-09T13:57:54.000Z", "8.01", "a.htm")]
        news, status = collect_sec_filings(NOW, START, UA, fetch=lambda *_: submissions(rows))
        self.assertEqual((news, status.status), ((), "ok"))

    def test_missing_user_agent_is_unavailable_without_request(self):
        def fail(*_):
            raise AssertionError("must not fetch")
        news, status = collect_sec_filings(NOW, START, None, fetch=fail)
        self.assertEqual((news, status.status), ((), "unavailable"))

    def test_wrong_company_or_ragged_columns_is_error(self):
        rows = [("8-K", "0001045810-26-000090", "2026-12-09T13:57:54.000Z", "8.01", "a.htm")]
        _, status = collect_sec_filings(NOW, START, UA, fetch=lambda *_: submissions(rows, cik="0000002488"))
        self.assertEqual(status.status, "error")
        ragged = json.loads(submissions(rows))
        ragged["filings"]["recent"]["items"] = []
        _, status = collect_sec_filings(NOW, START, UA, fetch=lambda *_: json.dumps(ragged).encode())
        self.assertEqual(status.status, "error")

    def test_http_failure_does_not_leak_user_agent(self):
        def forbidden(*_):
            raise urllib.error.HTTPError("https://data.sec.gov", 403, "Forbidden", {}, None)
        news, status = collect_sec_filings(NOW, START, UA, fetch=forbidden)
        self.assertEqual((news, status.status, status.detail), ((), "error", "HTTP 403"))
        self.assertNotIn("contact@", status.detail)


if __name__ == "__main__":
    unittest.main()
