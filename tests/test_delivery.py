import json
import unittest
from dataclasses import replace
from datetime import date, timedelta
from email import message_from_bytes, policy

from clever_trade.__main__ import fixture_report
import smtplib
import tempfile
from pathlib import Path
from unittest import mock

from clever_trade.delivery import (
    DRY_RUN_RECIPIENT, MailConfigError, build_message, dry_run_addresses, send_message, settings_from_env,
    subject_for, valid_address, write_eml,
)
from clever_trade.models import SourceResult
from clever_trade.reporting import render_evidence_json, render_html, render_markdown
from clever_trade.schedule import plan_checkpoints


FROM = "sender@example.test"
TO = "reader@example.test"


def message_for(report, run_name="brief-test-run"):
    return build_message(report, run_name, render_markdown(report), render_html(report),
                         render_evidence_json(report), FROM, TO)


class SubjectTests(unittest.TestCase):
    def test_subject_summarises_counts_and_marks_demo(self):
        subject = subject_for(fixture_report())
        self.assertEqual(subject, "[Clever-Trade]（演示） 手动运行 2026-12-09 · 新公告 1 · 新 SEC 1 · 新监管可能相关 1")

    def test_subject_uses_checkpoint_label_and_flags_failures(self):
        report = fixture_report()
        checkpoint = plan_checkpoints(date(2026, 12, 9))[1]
        error = SourceResult("Fictional feed", "error", "HTTP 500", report.generated_at)
        report = replace(report, demo=False, checkpoint=checkpoint, regulatory_statuses=(error,))
        subject = subject_for(report)
        self.assertTrue(subject.startswith("[Clever-Trade] 美股开盘前 2026-12-09"))
        self.assertTrue(subject.endswith("⚠ 部分来源失败"))

    def test_external_titles_never_reach_subject(self):
        report = fixture_report()
        evil = replace(report.sections[0].releases[0], title="Bcc: victim@example.test\r\nX: y")
        report = replace(report, sections=(replace(report.sections[0], releases=(evil,)),) + report.sections[1:])
        self.assertNotIn("victim", subject_for(report))


class HtmlTests(unittest.TestCase):
    def test_html_escapes_titles_and_link_attributes(self):
        report = fixture_report()
        evil = replace(report.sections[0].releases[0], title='<script>alert(1)</script>', url="https://ok.example/a?b=1&c=\"x\"")
        report = replace(report, sections=(replace(report.sections[0], releases=(evil,)),) + report.sections[1:])
        page = render_html(report)
        self.assertNotIn("<script>", page)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", page)
        self.assertIn('href="https://ok.example/a?b=1&amp;c=&quot;x&quot;"', page)

    def test_html_keeps_the_same_honesty_rules_as_markdown(self):
        report = fixture_report()
        error = SourceResult("Fictional feed", "error", "network error", report.generated_at)
        section = replace(report.sections[0], releases=(), release_statuses=(error,))
        page = render_html(replace(report, sections=(section,)))
        self.assertIn("官方新闻源未成功检查（Fictional feed），无法判断是否有新增信息", page)
        self.assertIn("⚠️ 演示数据", page)
        self.assertIn("该公司不在 SEC 申报", render_html(fixture_report()))
        self.assertIn("⚑ 可能相关（关键词：semiconductor）", page)


class MessageTests(unittest.TestCase):
    def test_message_has_text_html_and_json_attachment(self):
        report = fixture_report()
        raw = message_for(report).as_bytes()
        parsed = message_from_bytes(raw, policy=policy.default)
        self.assertEqual(parsed["To"], TO)
        self.assertEqual(parsed["X-Clever-Trade-Run"], "brief-test-run")
        self.assertEqual(parsed.get_content_type(), "multipart/mixed")
        self.assertIn("关注清单信息简报", parsed.get_body(("plain",)).get_content())
        self.assertIn("<h1>关注清单信息简报", parsed.get_body(("html",)).get_content())
        attachments = list(parsed.iter_attachments())
        self.assertEqual([part.get_filename() for part in attachments], ["brief-test-run.json"])
        self.assertEqual(json.loads(attachments[0].get_content())["demo"], True)

    def test_rejects_bad_addresses_and_run_names(self):
        report = fixture_report()
        with self.assertRaises(ValueError):
            build_message(report, "run", "t", "<p>h</p>", "{}", FROM, "reader@example.test\r\nBcc: x@y.test")
        with self.assertRaises(ValueError):
            build_message(report, "../run", "t", "<p>h</p>", "{}", FROM, TO)
        self.assertFalse(valid_address("no-at-sign"))
        self.assertTrue(valid_address("first.last+tag@example.test"))


SECRET = "abcd efgh ijkl mnop"
GOOD_ENV = {"SMTP_USER": "sender@example.test", "SMTP_APP_PASSWORD": SECRET, "MAIL_TO": "reader@example.test"}


class SettingsTests(unittest.TestCase):
    def test_gmail_defaults_and_password_normalised(self):
        settings = settings_from_env(GOOD_ENV)
        self.assertEqual((settings.host, settings.port), ("smtp.gmail.com", 465))
        self.assertEqual(settings.mail_from, "sender@example.test")
        self.assertEqual(settings.password, "abcdefghijklmnop")
        self.assertNotIn("abcd", repr(settings))

    def test_missing_or_invalid_values_name_the_variable_only(self):
        for env, fragment in (
            ({**GOOD_ENV, "MAIL_TO": ""}, "MAIL_TO is not set"),
            ({**GOOD_ENV, "SMTP_APP_PASSWORD": " "}, "SMTP_APP_PASSWORD is not set"),
            ({**GOOD_ENV, "MAIL_TO": "a@b.test\nBcc: c@d.test"}, "MAIL_TO is not a valid"),
            ({**GOOD_ENV, "SMTP_PORT": "99999"}, "SMTP_PORT"),
            ({**GOOD_ENV, "SMTP_HOST": "smtp.gmail.com/evil"}, "SMTP_HOST"),
        ):
            with self.subTest(fragment=fragment), self.assertRaises(MailConfigError) as caught:
                settings_from_env(env)
            self.assertIn(fragment, str(caught.exception))
            self.assertNotIn("abcd", str(caught.exception))

    def test_dry_run_needs_no_configuration(self):
        self.assertEqual(dry_run_addresses({}), (DRY_RUN_RECIPIENT, DRY_RUN_RECIPIENT))
        self.assertEqual(dry_run_addresses(GOOD_ENV), ("sender@example.test", "reader@example.test"))


class EmlTests(unittest.TestCase):
    def test_eml_is_written_once_and_never_overwritten(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "brief-test-run.eml"
            write_eml(message_for(fixture_report()), path)
            parsed = message_from_bytes(path.read_bytes(), policy=policy.default)
            self.assertEqual(parsed["X-Clever-Trade-Run"], "brief-test-run")
            with self.assertRaises(FileExistsError):
                write_eml(message_for(fixture_report()), path)


class SendTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.marker = Path(folder.name) / "brief-test-run.sent"
        self.settings = settings_from_env(GOOD_ENV)
        self.message = message_for(fixture_report())

    def fake_smtp(self, **behaviour):
        smtp = mock.MagicMock()
        smtp.__enter__.return_value = smtp
        smtp.send_message.return_value = behaviour.get("refused", {})
        if "login_error" in behaviour:
            smtp.login.side_effect = behaviour["login_error"]
        return smtp

    def test_sends_once_over_ssl_then_skips(self):
        smtp = self.fake_smtp()
        with mock.patch("smtplib.SMTP_SSL", return_value=smtp) as factory:
            first = send_message(self.message, self.settings, self.marker)
            second = send_message(self.message, self.settings, self.marker)
        self.assertEqual((first.status, second.status), ("sent", "skipped"))
        self.assertIn("not confirmed", first.detail)
        factory.assert_called_once()
        self.assertEqual(factory.call_args.args[:2], ("smtp.gmail.com", 465))
        smtp.login.assert_called_once_with("sender@example.test", "abcdefghijklmnop")
        smtp.send_message.assert_called_once_with(self.message, from_addr="sender@example.test", to_addrs=["reader@example.test"])
        self.assertTrue(self.marker.exists())

    def test_port_587_uses_starttls(self):
        settings = settings_from_env({**GOOD_ENV, "SMTP_PORT": "587"})
        smtp = self.fake_smtp()
        with mock.patch("smtplib.SMTP", return_value=smtp):
            self.assertEqual(send_message(self.message, settings, self.marker).status, "sent")
        smtp.starttls.assert_called_once()

    def test_failures_leave_no_marker_and_hide_credentials(self):
        cases = (
            (self.fake_smtp(login_error=smtplib.SMTPAuthenticationError(535, b"bad abcdefghijklmnop")), "login failed"),
            (self.fake_smtp(refused={"reader@example.test": (550, b"no")}), "refused"),
        )
        for smtp, fragment in cases:
            with self.subTest(fragment=fragment), mock.patch("smtplib.SMTP_SSL", return_value=smtp):
                result = send_message(self.message, self.settings, self.marker)
            self.assertEqual(result.status, "error")
            self.assertIn(fragment, result.detail)
            self.assertNotIn("abcdefghijklmnop", result.detail)
            self.assertFalse(self.marker.exists())
        with mock.patch("smtplib.SMTP_SSL", side_effect=OSError("down")):
            self.assertEqual(send_message(self.message, self.settings, self.marker).detail, "network error or timeout while sending")



class SubjectPrefixTests(unittest.TestCase):
    def test_non_production_environments_are_marked(self):
        from clever_trade.delivery import subject_prefix
        self.assertEqual(subject_prefix({}), "[Clever-Trade]")
        self.assertEqual(subject_prefix({"APP_ENV": "prod"}), "[Clever-Trade]")
        self.assertEqual(subject_prefix({"APP_ENV": "staging"}), "[Clever-Trade][STAGING]")
        self.assertEqual(subject_prefix({"APP_ENV": "x\r\nBcc: a@b.c"}), "[Clever-Trade]")


if __name__ == "__main__":
    unittest.main()
