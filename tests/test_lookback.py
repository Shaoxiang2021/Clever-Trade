import unittest
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from clever_trade.schedule import auto_lookback_start


NEW_YORK = ZoneInfo("America/New_York")
BERLIN = ZoneInfo("Europe/Berlin")


class AutoLookbackTests(unittest.TestCase):
    def test_monday_morning_in_berlin_reaches_back_to_friday(self):
        now = datetime(2026, 12, 7, 9, 30, tzinfo=BERLIN)
        start, basis = auto_lookback_start(now)
        self.assertEqual(start, datetime(2026, 12, 4, 10, 0, tzinfo=NEW_YORK))
        self.assertIn("2026-12-04", basis)

    def test_same_day_reports_share_previous_session_start(self):
        before_open = datetime(2026, 12, 9, 9, 0, tzinfo=NEW_YORK)
        after_open = datetime(2026, 12, 9, 10, 0, tzinfo=NEW_YORK)
        expected = datetime(2026, 12, 8, 10, 0, tzinfo=NEW_YORK)
        self.assertEqual(auto_lookback_start(before_open)[0], expected)
        self.assertEqual(auto_lookback_start(after_open)[0], expected)

    def test_after_us_holiday_reaches_previous_session(self):
        now = datetime(2026, 11, 27, 10, 0, tzinfo=NEW_YORK)
        self.assertEqual(auto_lookback_start(now)[0], datetime(2026, 11, 25, 10, 0, tzinfo=NEW_YORK))

    def test_naive_time_is_rejected(self):
        with self.assertRaises(ValueError):
            auto_lookback_start(datetime(2026, 12, 9, 10, 0))

    def test_window_never_exceeds_cap(self):
        now = datetime(2026, 12, 9, 10, 0, tzinfo=NEW_YORK)
        start, _ = auto_lookback_start(now)
        self.assertLessEqual(now - start, timedelta(hours=168))
        self.assertLess(start, now.astimezone(timezone.utc))


if __name__ == "__main__":
    unittest.main()
