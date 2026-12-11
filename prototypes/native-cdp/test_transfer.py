import json
from pathlib import Path
import tempfile
import unittest

import cdp
import console
import transfer


class TransferTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.src = self.root / "source.db"
        self.dst = self.root / "replica.db"
        cdp.init(self.src, {"disk0": 16, "disk1": 16}, budget=64)
        cdp.write(self.src, 1, "disk0", 0, b"ABCD")
        cdp.write(self.src, 2, "disk0", 2, b"xy")
        cdp.write(self.src, 3, "disk1", 0, b"12")

    def pack(self, name, after=0, limit=64):
        bundle = self.root / name
        transfer.pack(self.src, bundle, after, limit)
        return bundle

    def test_batch_resume_retry_and_export(self):
        first = self.pack("first", limit=1)
        next_batch = self.pack("next", after=1)
        transfer.init_target(self.dst, first)
        self.assertEqual(transfer.apply(self.dst, first), 1)
        self.assertEqual(console.report(self.src, self.dst)["lag"], "2")
        self.assertEqual(transfer.apply(self.dst, next_batch), 3)
        self.assertEqual(transfer.apply(self.dst, next_batch), 3)
        self.assertEqual(transfer.apply(self.dst, first), 3)
        self.assertEqual(cdp.image(self.dst, "disk0", 1)[:4], b"ABCD")
        self.assertEqual(cdp.image(self.dst, "disk0", 3)[:4], b"ABxy")
        self.assertEqual(cdp.image(self.dst, "disk1", 3)[:2], b"12")
        report = console.report(self.src, self.dst)
        self.assertEqual(report["state"], "aligned")
        self.assertEqual(report["history"][0], ["3", "disk1", 0, 2])

    def test_invalid_last_record_rolls_back_whole_batch(self):
        batch = self.pack("altered")
        transfer.init_target(self.dst, batch)
        contents = json.loads(batch.read_text())
        contents["entries"][-1][2] = "3333"
        batch.write_text(json.dumps(contents))
        with self.assertRaisesRegex(cdp.CDPError, "diverge"):
            transfer.apply(self.dst, batch)
        self.assertEqual(cdp.status(self.dst)["durable_sequence"], 0)
        self.assertEqual(cdp.image(self.dst, "disk0"), bytes(16))

    def test_gap_wrong_group_and_existing_output(self):
        first = self.pack("first", limit=1)
        later = self.pack("later", after=1)
        with self.assertRaisesRegex(cdp.CDPError, "sequence zero"):
            transfer.init_target(self.dst, later)
        transfer.init_target(self.dst, first)
        with self.assertRaisesRegex(cdp.CDPError, "required base"):
            transfer.apply(self.dst, later)
        previous_bytes = first.read_bytes()
        with self.assertRaises(FileExistsError):
            transfer.pack(self.src, first)
        self.assertEqual(first.read_bytes(), previous_bytes)
        other = self.root / "unrelated.db"
        cdp.init(other, {"disk0": 16, "disk1": 16})
        self.assertEqual(console.report(other, self.dst)["state"], "mismatch")
        self.assertIsNone(console.report(other, self.dst)["replica"])

    def test_full_replica_keeps_existing_recovery_point(self):
        first = self.pack("first", limit=1)
        group = cdp.status(self.src)["group"]
        cdp.init(self.dst, {"disk0": 16, "disk1": 16}, budget=8, group_id=group)
        self.assertEqual(transfer.apply(self.dst, first), 1)
        with self.assertRaisesRegex(cdp.CDPError, "budget exhausted"):
            transfer.apply(self.dst, self.pack("second", after=1))
        self.assertEqual(cdp.status(self.dst)["durable_sequence"], 1)
        self.assertEqual(cdp.image(self.dst, "disk0")[:4], b"ABCD")


if __name__ == "__main__":
    unittest.main()
