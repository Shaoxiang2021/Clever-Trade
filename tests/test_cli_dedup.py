import tempfile
import unittest
from contextlib import redirect_stdout
from dataclasses import replace
from io import StringIO
from pathlib import Path
from unittest import mock

from clever_trade.__main__ import fixture_report, main
from clever_trade.state import load_seen


MAIL_ENV = {"SMTP_USER": "sender@example.test", "SMTP_APP_PASSWORD": "abcd efgh ijkl mnop", "MAIL_TO": "reader@example.test"}


def fake_smtp():
    smtp = mock.MagicMock()
    smtp.__enter__.return_value = smtp
    smtp.send_message.return_value = {}
    return smtp


class CliDedupTests(unittest.TestCase):
    """No network, no real .env: collectors, .env loading and SMTP are all patched."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.state = self.root / "state" / "seen.json"
        self.report = replace(fixture_report(), demo=False)

    def run_live(self, *flags, env=MAIL_ENV, smtp=None):
        output = StringIO()
        with mock.patch("clever_trade.__main__.live_report", return_value=self.report), \
                mock.patch("clever_trade.__main__.load_env_file", return_value=()), \
                mock.patch.dict("os.environ", env, clear=True), \
                mock.patch("smtplib.SMTP_SSL", return_value=smtp or fake_smtp()) as factory, \
                redirect_stdout(output):
            code = main(["--mode", "live", "--output-dir", str(self.root / "out"), "--state-file", str(self.state), *flags])
        return code, output.getvalue(), factory

    def test_successful_send_remembers_items_and_next_brief_folds_them(self):
        code, out, _ = self.run_live("--send")
        self.assertEqual(code, 0)
        self.assertIn("Dedup: 3 new item(s) remembered as sent", out)
        self.assertEqual(len(load_seen(self.state).entries), 3)
        smtp = fake_smtp()
        code, out, _ = self.run_live("--send", smtp=smtp)
        self.assertIn("Dedup: 0 new item(s)", out)
        subject = smtp.send_message.call_args.args[0]["Subject"]
        self.assertIn("新公告 0 · 新 SEC 0 · 新监管可能相关 0", subject)
        # Both runs share the fixture timestamp, so file names only differ by a random suffix:
        # take the second report's path from its own output instead of sorting names.
        second = Path(next(line.split("Report: ", 1)[1] for line in out.splitlines() if line.startswith("Report: ")))
        self.assertIn("此前已报告", second.read_text(encoding="utf-8"))

    def test_preview_and_plain_live_runs_never_remember(self):
        self.run_live("--email-dry-run")
        self.run_live()
        self.assertFalse(self.state.exists())

    def test_failed_send_does_not_remember(self):
        code, out, _ = self.run_live("--send", env={})
        self.assertEqual(code, 3)
        self.assertFalse(self.state.exists())

    def test_broken_state_still_sends_and_is_announced(self):
        self.state.parent.mkdir(parents=True)
        self.state.write_text("{broken", encoding="utf-8")
        smtp = fake_smtp()
        code, _, _ = self.run_live("--send", smtp=smtp)
        self.assertEqual(code, 0)
        body = smtp.send_message.call_args.args[0].get_body(("plain",)).get_content()
        self.assertIn("去重记录无法读取，本次全部按新条目处理", body)
        self.assertTrue(load_seen(self.state).available)

    def test_demo_never_touches_state(self):
        output = StringIO()
        with mock.patch("clever_trade.__main__.load_env_file", return_value=()), \
                mock.patch.dict("os.environ", MAIL_ENV, clear=True), \
                mock.patch("smtplib.SMTP_SSL", return_value=fake_smtp()), redirect_stdout(output):
            main(["--mode", "demo", "--send", "--output-dir", str(self.root / "out"), "--state-file", str(self.state)])
        self.assertFalse(self.state.exists())


if __name__ == "__main__":
    unittest.main()
