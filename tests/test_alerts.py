import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from email import policy
from email.parser import BytesParser
from pathlib import Path
from unittest import mock

from clever_trade import alerts
from clever_trade.config import load_config
from clever_trade.delivery import DeliveryResult
from clever_trade.state import load_seen, record_seen


NOW = datetime(2026, 12, 11, 21, 30, tzinfo=timezone.utc)
CONFIG = load_config()


def submissions(cik, rows):
    """rows: (form, accession, minutes ago, items)."""
    def at(minutes):
        return (NOW - timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    return {"cik": str(cik), "filings": {"recent": {
        "form": [row[0] for row in rows], "accessionNumber": [row[1] for row in rows],
        "acceptanceDateTime": [at(row[2]) for row in rows], "items": [row[3] for row in rows],
        "primaryDocument": ["doc.htm" for _ in rows],
    }}}


def fake_fetch(failing=()):
    nvda = submissions(1045810, [
        ("8-K", "0001045810-26-000101", 10, "2.02,9.01"),
        ("4", "0001045810-26-000102", 20, ""),
        ("10-Q", "0001045810-26-000103", 30, ""),          # not an alert form
        ("8-K", "0001045810-26-000099", 60 * 30, "8.01"),  # older than 24 hours
    ])
    def fetch(url, headers, max_bytes):
        if any(f"CIK{cik:010d}" in url for cik in failing):
            raise OSError("down")
        for watch in CONFIG.watch:
            if watch.sec_cik and f"CIK{watch.sec_cik:010d}" in url:
                return json.dumps(nvda if watch.sec_cik == 1045810 else submissions(watch.sec_cik, [])).encode()
        raise AssertionError(url)
    return fetch


class AlertTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.state = str(self.root / "seen.json")
        patcher = mock.patch.dict("os.environ", {"SEC_USER_AGENT": "Test agent test@example.test"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_only_new_alert_forms_within_24_hours(self):
        batch = alerts.collect_alerts(NOW, CONFIG, "ua", load_seen(self.state), fake_fetch())
        self.assertEqual([item.tags[0] for item in batch.items], ["4", "8-K"])
        self.assertEqual(alerts.subject_for_alert(batch), "[Clever-Trade] SEC 即时提醒 · NVDA 4 · NVDA 8-K")
        self.assertIn("2.02", render := alerts.render_alert_text(batch))
        self.assertIn("不构成投资建议", render)

    def test_items_already_in_a_brief_are_skipped(self):
        first = alerts.collect_alerts(NOW, CONFIG, "ua", load_seen(self.state), fake_fetch())
        record_seen(self.state, load_seen(self.state), [first.items[1].url], "brief-x", NOW)
        batch = alerts.collect_alerts(NOW, CONFIG, "ua", load_seen(self.state), fake_fetch())
        self.assertEqual([item.tags[0] for item in batch.items], ["4"])

    def run_alert(self, send, result=DeliveryResult("sent", "ok"), fetch=None):
        with mock.patch("clever_trade.delivery.send_message", return_value=result) as sender, \
             mock.patch.dict("os.environ", {"SMTP_USER": "bot@example.test", "SMTP_APP_PASSWORD": "x", "MAIL_TO": "me@example.test"}):
            code = alerts.run_alert(self.state, self.root / "out", send, NOW, CONFIG, fetch or fake_fetch())
        return code, sender

    def test_sent_alert_is_remembered_and_not_repeated(self):
        code, sender = self.run_alert(send=True)
        self.assertEqual(code, 0)
        message = sender.call_args.args[0]
        self.assertIn("SEC 即时提醒", message["Subject"])
        self.assertEqual(len(load_seen(self.state).entries), 2)
        code, sender = self.run_alert(send=True)
        self.assertEqual(code, 0)
        sender.assert_not_called()

    def test_failed_send_is_not_remembered(self):
        code, _ = self.run_alert(send=True, result=DeliveryResult("error", "SMTP error"))
        self.assertEqual(code, 3)
        self.assertEqual(load_seen(self.state).entries, {})

    def test_dry_run_writes_preview_only(self):
        code, sender = self.run_alert(send=False)
        self.assertEqual(code, 0)
        sender.assert_not_called()
        [eml] = (self.root / "out").glob("alert-*.eml")
        message = BytesParser(policy=policy.default).parse(eml.open("rb"))
        self.assertIn("NVDA 8-K", message["Subject"])
        self.assertEqual(load_seen(self.state).entries, {})

    def test_all_sec_failures_and_broken_record_are_errors(self):
        ciks = [watch.sec_cik for watch in CONFIG.watch if watch.sec_cik]
        code, sender = self.run_alert(send=True, fetch=fake_fetch(failing=ciks))
        self.assertEqual(code, 2)
        sender.assert_not_called()
        Path(self.state).write_text("{broken", encoding="utf-8")
        code, sender = self.run_alert(send=True)
        self.assertEqual(code, 2)
        sender.assert_not_called()

    def test_partial_failure_still_alerts_and_says_so(self):
        batch = alerts.collect_alerts(NOW, CONFIG, "ua", load_seen(self.state), fake_fetch(failing=[1318605]))
        self.assertEqual(len(batch.items), 2)
        self.assertIn("部分来源检查失败", alerts.render_alert_text(batch))


if __name__ == "__main__":
    unittest.main()
