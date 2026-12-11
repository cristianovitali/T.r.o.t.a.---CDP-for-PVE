"""Exercise the adapter callbacks without requiring a running nbdkit."""
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import cdp
import io_lab
import nbd_capture as capture


class CaptureTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Path(directory.name) / "capture.db"
        adapter = patch.object(capture, "database", self.db)
        adapter.start()
        self.addCleanup(adapter.stop)
        module = patch.dict("sys.modules", {"nbdkit": SimpleNamespace(FUA_NATIVE=2, FLAG_FUA=2)})
        module.start()
        self.addCleanup(module.stop)

    def test_overlap_flush_and_native_fua(self):
        capture.init_lab(self.db)
        capture.config_complete()
        handle = capture.open(False)
        self.assertEqual(capture.can_fua(handle), 2)
        capture.pwrite(handle, memoryview(b"A" * 8192), 0, 0)
        capture.flush(handle, 0)
        capture.pwrite(handle, memoryview(b"B" * 4096), 4096, 2)
        read = bytearray(8192)
        capture.pread(handle, read, 0, 0)
        self.assertEqual(read, b"A" * 4096 + b"B" * 4096)
        io_lab.check(self.db)

    def test_capacity_failure_rolls_back_a_whole_split_request(self):
        capture.init_lab(self.db, budget=cdp.MAX_WRITE_BYTES * 2)
        data = memoryview(b"X" * (cdp.MAX_WRITE_BYTES + 512))
        with self.assertRaisesRegex(cdp.CDPError, "budget exhausted"):
            capture.pwrite(capture.open(False), data, 0, 0)
        self.assertEqual(cdp.status(self.db)["durable_sequence"], 0)
        self.assertEqual(cdp.image(self.db, capture.VOLUME), bytes(capture.SIZE))
        with closing(cdp.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM capture_event").fetchone()[0], 0)

    def test_refuse_read_only_and_non_lab_export(self):
        cdp.init(self.db, {capture.VOLUME: capture.SIZE})
        with self.assertRaisesRegex(sqlite3.OperationalError, "capture_event"):
            capture.config_complete()
        with self.assertRaisesRegex(cdp.CDPError, "read-only"):
            capture.pwrite(capture.open(True), memoryview(b"X"), 0, 0)


if __name__ == "__main__":
    unittest.main()
