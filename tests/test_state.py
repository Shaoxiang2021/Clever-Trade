import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from clever_trade.state import SeenState, load_seen, record_seen


NOW = datetime(2026, 12, 11, 15, 0, tzinfo=timezone.utc)
A = "https://www.sec.gov/Archives/edgar/data/1/a/"
B = "https://example.test/b"


class StateTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "state" / "seen.json"

    def test_missing_file_is_a_normal_first_run(self):
        state = load_seen(self.path)
        self.assertEqual((dict(state.entries), state.available), ({}, True))

    def test_round_trip_keeps_first_report_time(self):
        self.assertEqual(record_seen(self.path, load_seen(self.path), [A, B, A], "run-1", NOW), 2)
        later = NOW + timedelta(hours=1)
        self.assertEqual(record_seen(self.path, load_seen(self.path), [A], "run-2", later), 0)
        state = load_seen(self.path)
        self.assertEqual(state.entries[A].first_reported_at, NOW)
        self.assertEqual(state.entries[A].run_name, "run-1")
        self.assertEqual(list(self.path.parent.glob(".seen-*")), [])

    def test_old_entries_are_pruned(self):
        record_seen(self.path, SeenState(), [A], "old", NOW - timedelta(days=31))
        record_seen(self.path, load_seen(self.path), [B], "new", NOW)
        self.assertEqual(set(load_seen(self.path).entries), {B})

    def test_broken_file_is_unavailable_not_fatal(self):
        self.path.parent.mkdir(parents=True)
        for content in ("{not json", json.dumps({"version": 1, "entries": {"http://x": {"first_reported_at": NOW.isoformat(), "run": "r"}}}),
                        json.dumps({"version": 2, "entries": {}}),
                        json.dumps({"version": 1, "entries": {A: {"first_reported_at": "2026-12-11T15:00:00", "run": "r"}}})):
            with self.subTest(content=content[:30]):
                self.path.write_text(content, encoding="utf-8")
                state = load_seen(self.path)
                self.assertFalse(state.available)
                self.assertEqual(dict(state.entries), {})
                self.assertIn("全部按新条目处理", state.problem)

    def test_recording_after_broken_file_repairs_it(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("{broken", encoding="utf-8")
        record_seen(self.path, load_seen(self.path), [A], "run", NOW)
        self.assertTrue(load_seen(self.path).available)

    def test_first_tracked_observation_is_separate_and_legacy_time_stays_unknown(self):
        record_seen(self.path, load_seen(self.path), [A], "old", NOW)
        observation = NOW + timedelta(hours=1)
        record_seen(self.path, load_seen(self.path), [A, B], "new", NOW + timedelta(hours=2),
                    observations={A: observation, B: observation})
        entries = load_seen(self.path).entries
        self.assertIsNone(entries[A].first_observed_at)
        self.assertEqual(entries[B].first_observed_at, observation)
        self.assertEqual(entries[B].first_reported_at, NOW + timedelta(hours=2))


if __name__ == "__main__":
    unittest.main()
