import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from clever_trade import lambda_handler


class FakeS3:
    def __init__(self, fail=()):
        self.puts = []
        self.fail = set(fail)

    def put_object(self, Bucket, Key, Body):
        if Key.rsplit("/", 1)[-1] in self.fail:
            raise RuntimeError("denied")
        self.puts.append((Bucket, Key))


ENV = {"STATE_URI": "s3://bucket/state/seen.json", "ARCHIVE_URI": "s3://bucket/reports/", "SSM_PREFIX": "/clever-trade/dev/"}


class BriefHandlerTests(unittest.TestCase):
    def setUp(self):
        patches = [
            mock.patch.dict("os.environ", ENV),
            mock.patch.object(lambda_handler, "load_ssm_parameters", return_value=("SMTP_USER",)),
            mock.patch.object(lambda_handler, "archive", return_value=["reports/x"]),
            mock.patch.object(lambda_handler, "scheduled_today", return_value=True),
            mock.patch.object(lambda_handler, "_secrets_loaded", False),
        ]
        for patch in patches:
            self.addCleanup(patch.stop)
        self.env, self.ssm, self.archive, self.today, _ = [patch.start() for patch in patches]
        self.run = mock.patch.object(lambda_handler, "run_cli", return_value=(0, "")).start()
        self.addCleanup(mock.patch.stopall)

    def args(self):
        return self.run.call_args.args[0]

    def test_scheduled_brief_sends_with_cloud_state_and_checkpoint(self):
        self.assertEqual(lambda_handler.brief({"checkpoint": "us_after_open"}), {"status": "ok", "archived": 1})
        args = self.args()
        self.assertEqual(args[:2], ["--mode", "live"])
        self.assertIn("s3://bucket/state/seen.json", args)
        self.assertEqual(args[-3:], ["--checkpoint", "us_after_open", "--send"])
        self.ssm.assert_called_once_with("/clever-trade/dev/")

    def test_secrets_are_loaded_once_per_container(self):
        lambda_handler.brief({"dry_run": True})
        lambda_handler.brief({"dry_run": True})
        self.ssm.assert_called_once()
        self.assertEqual(self.args()[-1], "--email-dry-run")
        self.assertNotIn("--checkpoint", self.args())

    def test_market_closed_is_skipped_without_running(self):
        self.today.return_value = False
        self.assertEqual(lambda_handler.brief({"checkpoint": "xetra_after_open"})["status"], "skipped")
        self.run.assert_not_called()

    def test_demo_needs_no_secrets_or_state(self):
        lambda_handler.brief({"demo": True})
        self.assertEqual(self.args()[:2], ["--mode", "demo"])
        self.assertEqual(self.args()[-1], "--email-dry-run")
        self.ssm.assert_not_called()

    def test_failure_raises_so_the_alarm_fires_but_output_is_archived(self):
        self.run.return_value = (3, "Email error")
        with self.assertRaises(lambda_handler.RunFailed):
            lambda_handler.brief({"checkpoint": "us_after_open"})
        self.archive.assert_called_once()

    def test_missing_state_location_is_a_clear_failure(self):
        with mock.patch.dict("os.environ", {"STATE_URI": ""}):
            with self.assertRaisesRegex(lambda_handler.RunFailed, "STATE_URI"):
                lambda_handler.brief({"dry_run": True})

    def test_unknown_checkpoint_is_rejected(self):
        with self.assertRaises(ValueError):
            lambda_handler.brief({"checkpoint": "whenever"})


class AlertHandlerTests(unittest.TestCase):
    def test_alert_runs_with_cloud_state_and_raises_on_failure(self):
        with mock.patch.dict("os.environ", ENV), \
             mock.patch.object(lambda_handler, "load_ssm_parameters", return_value=()), \
             mock.patch.object(lambda_handler, "archive", return_value=[]), \
             mock.patch("clever_trade.alerts.run_alert", return_value=0) as run:
            self.assertEqual(lambda_handler.alert({})["status"], "ok")
            self.assertEqual(run.call_args.args[0], "s3://bucket/state/seen.json")
            self.assertTrue(run.call_args.kwargs["send"])
            lambda_handler.alert({"dry_run": True})
            self.assertFalse(run.call_args.kwargs["send"])
            run.return_value = 2
            with self.assertRaises(lambda_handler.RunFailed):
                lambda_handler.alert({})


class ArchiveTests(unittest.TestCase):
    def test_files_go_under_a_dated_prefix_and_failures_are_not_fatal(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ("brief.md", "brief.json", "brief.eml"):
                (Path(folder) / name).write_text("x")
            s3 = FakeS3(fail={"brief.eml"})
            stored = lambda_handler.archive(Path(folder), "s3://bucket/reports/", datetime(2026, 12, 11, tzinfo=timezone.utc), s3)
        self.assertEqual(stored, ["reports/2026/12/11/brief.json", "reports/2026/12/11/brief.md"])
        self.assertEqual(lambda_handler.archive(Path("."), None, datetime.now(timezone.utc)), [])


class RunCliTests(unittest.TestCase):
    def test_demo_run_and_argparse_errors_return_codes(self):
        with tempfile.TemporaryDirectory() as folder:
            code, output = lambda_handler.run_cli(["--mode", "demo", "--output-dir", folder])
            self.assertEqual(code, 0)
            self.assertIn("Report:", output)
        code, output = lambda_handler.run_cli(["--mode", "nonsense"])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
