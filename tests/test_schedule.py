import unittest
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from clever_trade.schedule import plan_checkpoints, resolve_checkpoint


BERLIN = ZoneInfo("Europe/Berlin")


class ScheduleTests(unittest.TestCase):
    def test_normal_winter_day(self):
        plan = plan_checkpoints(date(2026, 12, 9))
        self.assertEqual([item.code for item in plan], [
            "xetra_after_open", "us_before_open", "us_after_open",
        ])
        self.assertEqual(
            [item.scheduled_at.astimezone(BERLIN).strftime("%H:%M %Z") for item in plan],
            ["09:30 CET", "15:00 CET", "16:00 CET"],
        )
        self.assertTrue(all(not item.early_close for item in plan))

    def test_us_and_europe_dst_mismatch_week(self):
        plan = plan_checkpoints(date(2026, 3, 16))
        self.assertEqual(
            [item.scheduled_at.astimezone(BERLIN).strftime("%H:%M %Z") for item in plan],
            ["09:30 CET", "14:00 CET", "15:00 CET"],
        )
        after_europe_switch = plan_checkpoints(date(2026, 3, 30))
        self.assertEqual(
            [item.scheduled_at.astimezone(BERLIN).strftime("%H:%M %Z") for item in after_europe_switch],
            ["09:30 CEST", "15:00 CEST", "16:00 CEST"],
        )

    def test_holidays_are_independent(self):
        self.assertEqual(plan_checkpoints(date(2026, 1, 1)), ())
        self.assertEqual(
            [item.code for item in plan_checkpoints(date(2026, 11, 26))],
            ["xetra_after_open"],
        )
        self.assertEqual(
            [item.code for item in plan_checkpoints(date(2026, 12, 24))],
            ["us_before_open", "us_after_open"],
        )

    def test_early_closes_are_marked(self):
        us_plan = plan_checkpoints(date(2026, 11, 27))
        self.assertTrue(us_plan[1].early_close)
        self.assertEqual(us_plan[1].session_close.astimezone(ZoneInfo("America/New_York")).hour, 13)
        xetra_plan = plan_checkpoints(date(2026, 12, 30))
        self.assertTrue(xetra_plan[0].early_close)
        self.assertEqual(xetra_plan[0].session_close.astimezone(BERLIN).hour, 14)

    def test_manual_checkpoint_requires_nearby_time_and_open_market(self):
        planned = plan_checkpoints(date(2026, 12, 9))[1]
        self.assertEqual(resolve_checkpoint(planned.code, planned.scheduled_at + timedelta(minutes=5)), planned)
        with self.assertRaisesRegex(ValueError, "outside the 5-minute"):
            resolve_checkpoint(planned.code, planned.scheduled_at + timedelta(minutes=6))
        with self.assertRaisesRegex(ValueError, "market closed"):
            resolve_checkpoint("us_before_open", datetime(2026, 11, 26, 14, tzinfo=timezone.utc))
        with self.assertRaisesRegex(ValueError, "timezone"):
            resolve_checkpoint("us_before_open", datetime(2026, 12, 9, 14))

    def test_invalid_date_and_code(self):
        with self.assertRaisesRegex(ValueError, "day must be a date"):
            plan_checkpoints(datetime(2026, 12, 9))
        with self.assertRaisesRegex(ValueError, "unknown checkpoint"):
            resolve_checkpoint("unknown", datetime(2026, 12, 9, 14, tzinfo=timezone.utc))


if __name__ == "__main__":
    unittest.main()
