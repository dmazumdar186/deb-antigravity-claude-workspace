"""Offline tests for d1_backup.offsite_copy (fake S3 client, no network)."""

import sys, tempfile, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import d1_backup as B  # noqa: E402


class Fake:
    def __init__(self, corrupt=False, boom=False):
        self.o, self.corrupt, self.boom = {}, corrupt, boom

    def put_object(self, Bucket, Key, Body, Metadata, ServerSideEncryption):
        if self.boom:
            raise RuntimeError("denied")
        self.o[(Bucket, Key)] = (Body, Metadata)

    def head_object(self, Bucket, Key):
        b, m = self.o[(Bucket, Key)]
        return {"ContentLength": len(b) + (1 if self.corrupt else 0), "Metadata": m}


class T(unittest.TestCase):
    def setUp(self):
        self.f = Path(tempfile.mkdtemp()) / "x.sql"
        self.f.write_bytes(b"select 1;")
        self.h = B.sha256_file(self.f)

    def run_(self, c, env=None):
        with mock.patch.dict("os.environ", env or {}, clear=True):
            return B.offsite_copy(self.f, "d1/2026-11-30.sql", self.h, 9, client=c)

    def test_ok_default_bucket(self):
        c = Fake()
        self.assertEqual(self.run_(c)["offsite"], "ok")
        self.assertIn(("greenjobs-d1-offsite-eu", "d1/2026-11-30.sql"), c.o)

    def test_env_bucket(self):
        self.assertEqual(
            self.run_(Fake(), {"GREENJOBS_OFFSITE_BUCKET": "b2"})["offsite_bucket"],
            "b2",
        )

    def test_size_mismatch_fails(self):
        self.assertEqual(self.run_(Fake(corrupt=True))["offsite"], "failed")

    def test_error_fails_not_raises(self):
        self.assertEqual(self.run_(Fake(boom=True))["offsite"], "failed")

    def test_skipped_without_env(self):
        self.assertEqual(self.run_(None)["offsite"], "skipped")


if __name__ == "__main__":
    unittest.main()
