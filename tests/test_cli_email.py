import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from email import message_from_bytes, policy
from io import StringIO
from pathlib import Path
from unittest import mock

from clever_trade.__main__ import main


MAIL_ENV = {"SMTP_USER": "sender@example.test", "SMTP_APP_PASSWORD": "abcd efgh ijkl mnop", "MAIL_TO": "reader@example.test"}


class CliEmailTests(unittest.TestCase):
    """The real repository .env is never read here: load_env_file is patched and os.environ isolated."""

    def run_cli(self, args, env):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        output = StringIO()
        with mock.patch("clever_trade.__main__.load_env_file", return_value=()), \
                mock.patch.dict("os.environ", env, clear=True), redirect_stdout(output):
            code = main(args + ["--output-dir", folder.name])
        return code, output.getvalue(), Path(folder.name)

    def test_dry_run_writes_eml_and_sends_nothing(self):
        with mock.patch("smtplib.SMTP_SSL") as smtp:
            code, out, folder = self.run_cli(["--mode", "demo", "--email-dry-run"], {})
        self.assertEqual(code, 0)
        smtp.assert_not_called()
        [eml] = folder.glob("*.eml")
        parsed = message_from_bytes(eml.read_bytes(), policy=policy.default)
        self.assertEqual(parsed["To"], "dry-run@example.invalid")
        self.assertIn("not sent", out)
        self.assertEqual(list(folder.glob("*.sent")), [])

    def test_send_without_configuration_fails_clearly(self):
        with mock.patch("smtplib.SMTP_SSL") as smtp:
            code, out, folder = self.run_cli(["--mode", "demo", "--send"], {})
        self.assertEqual(code, 3)
        smtp.assert_not_called()
        self.assertIn("Email not sent: SMTP_USER is not set", out)

    def test_send_succeeds_once_and_never_prints_password(self):
        smtp = mock.MagicMock()
        smtp.__enter__.return_value = smtp
        smtp.send_message.return_value = {}
        with mock.patch("smtplib.SMTP_SSL", return_value=smtp):
            code, out, folder = self.run_cli(["--mode", "demo", "--send"], MAIL_ENV)
        self.assertEqual(code, 0)
        self.assertIn("Email sent: accepted by the SMTP server", out)
        self.assertNotIn("abcd", out)
        self.assertEqual(len(list(folder.glob("*.sent"))), 1)
        sent = smtp.send_message.call_args.args[0]
        self.assertTrue(sent["Subject"].startswith("[Clever-Trade]（演示）"))

    def test_email_flags_rejected_outside_demo_and_live(self):
        for args in (["--mode", "plan", "--send"], ["--mode", "demo", "--send", "--email-dry-run"]):
            with self.subTest(args=args), redirect_stderr(StringIO()), self.assertRaises(SystemExit) as failure:
                main(args)
            self.assertEqual(failure.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
