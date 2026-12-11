import io
import unittest
from datetime import datetime, timezone

from clever_trade.state import LocalStore, S3Store, StateConflict, load_seen, open_store, record_seen


NOW = datetime(2026, 12, 11, 15, 0, tzinfo=timezone.utc)
A = "https://www.sec.gov/Archives/edgar/data/1/a/"
B = "https://example.test/b"
C = "https://example.test/c"


class ClientError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class FakeS3:
    """In-memory S3 with ETags and conditional puts, like the real API."""

    def __init__(self):
        self.objects = {}
        self.version = 0
        self.before_put = None

    def get_object(self, Bucket, Key):
        if (Bucket, Key) not in self.objects:
            raise ClientError("NoSuchKey")
        body, etag = self.objects[(Bucket, Key)]
        return {"Body": io.BytesIO(body), "ETag": etag}

    def put_object(self, Bucket, Key, Body, ContentType, IfMatch=None, IfNoneMatch=None):
        if self.before_put:
            hook, self.before_put = self.before_put, None
            hook()
        current = self.objects.get((Bucket, Key))
        if IfNoneMatch == "*" and current is not None or IfMatch is not None and (current is None or current[1] != IfMatch):
            raise ClientError("PreconditionFailed")
        self.version += 1
        self.objects[(Bucket, Key)] = (Body, f'"v{self.version}"')


class S3StateTests(unittest.TestCase):
    def setUp(self):
        self.s3 = FakeS3()
        self.store = S3Store("bucket", "state/seen.json", client=self.s3)

    def test_open_store_parses_locations(self):
        store = open_store("s3://my-bucket/state/seen.json")
        self.assertEqual((store.bucket, store.key), ("my-bucket", "state/seen.json"))
        self.assertIsInstance(open_store("data/seen.json"), LocalStore)
        with self.assertRaises(ValueError):
            open_store("s3://bucket-only")

    def test_round_trip_and_first_write_requires_absent_object(self):
        self.assertEqual(load_seen(self.store).entries, {})
        self.assertEqual(record_seen(self.store, load_seen(self.store), [A], "run-1", NOW), 1)
        state = load_seen(self.store)
        self.assertEqual((set(state.entries), state.token), ({A}, '"v1"'))

    def test_concurrent_writer_is_merged_not_overwritten(self):
        record_seen(self.store, load_seen(self.store), [A], "run-1", NOW)
        mine = load_seen(self.store)
        # another run records C after we read, before we write
        self.s3.before_put = lambda: record_seen(S3Store("bucket", "state/seen.json", client=self.s3), load_seen(self.store), [C], "alert", NOW)
        self.assertEqual(record_seen(self.store, mine, [B], "run-2", NOW), 1)
        self.assertEqual(set(load_seen(self.store).entries), {A, B, C})

    def test_persistent_conflict_is_raised(self):
        class AlwaysConflict(FakeS3):
            def put_object(self, **kwargs):
                raise ClientError("PreconditionFailed")
        store = S3Store("bucket", "key", client=AlwaysConflict())
        with self.assertRaises(StateConflict):
            record_seen(store, load_seen(store), [A], "run", NOW)

    def test_access_errors_make_state_unavailable_not_fatal(self):
        class Denied(FakeS3):
            def get_object(self, **kwargs):
                raise ClientError("AccessDenied")
        state = load_seen(S3Store("bucket", "key", client=Denied()))
        self.assertFalse(state.available)
        self.assertIn("全部按新条目处理", state.problem)

    def test_broken_object_is_repaired_with_its_etag(self):
        self.s3.objects[("bucket", "state/seen.json")] = (b"{broken", '"v0"')
        state = load_seen(self.store)
        self.assertEqual((state.available, state.token), (False, '"v0"'))
        record_seen(self.store, state, [A], "run", NOW)
        self.assertTrue(load_seen(self.store).available)


if __name__ == "__main__":
    unittest.main()
