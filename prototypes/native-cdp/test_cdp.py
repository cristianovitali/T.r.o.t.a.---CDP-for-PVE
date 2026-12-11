from contextlib import closing
import os
from pathlib import Path
import random
import signal
import subprocess
import sys
import tempfile
import unittest

import cdp


@unittest.skipUnless(os.name == "posix", "Disposable crash tests require POSIX")
class CDPTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.directory = Path(scratch.name)
        self.source = self.directory / "source.db"
        self.replica = self.directory / "replica.db"
        cdp.init(self.source, {"a": 8, "b": 8})
        cdp.init_replica(self.replica, self.source)

    def test_replicate_resume_and_multivolume_history(self):
        trace = [(1, "a", 0, b"ABCD"), (2, "b", 2, b"12"), (3, "a", 2, b"xy")]
        for change in trace:
            cdp.write(self.source, *change)
        for _ in trace:
            cdp.replicate(self.source, self.replica, limit=1)
        self.assertEqual(cdp.replicate(self.source, self.replica), 3)
        expected = [
            (bytes(8), bytes(8)),
            (b"ABCD" + bytes(4), bytes(8)),
            (b"ABCD" + bytes(4), bytes(2) + b"12" + bytes(4)),
            (b"ABxy" + bytes(4), bytes(2) + b"12" + bytes(4)),
        ]
        for cut, pair in enumerate(expected):
            for db in (self.source, self.replica):
                self.assertEqual(tuple(cdp.image(db, v, cut) for v in ("a", "b")), pair)
        self.assertEqual(cdp.status(self.source)["digest"], cdp.status(self.replica)["digest"])

    def test_seeded_replay_of_all_multivolume_cuts(self):
        rng = random.Random(997)
        reference = {"a": bytearray(8), "b": bytearray(8)}
        cuts = [tuple(map(bytes, reference.values()))]
        for seq in range(1, 201):
            volume = rng.choice(("a", "b"))
            offset = rng.randrange(8)
            size = rng.randint(1, 8 - offset)
            payload = rng.randbytes(size)
            reference[volume][offset:offset + size] = payload
            cuts.append(tuple(map(bytes, reference.values())))
            cdp.write(self.source, seq, volume, offset, payload)
        for end in range(17, 205, 17):
            self.assertEqual(cdp.replicate(self.source, self.replica, limit=17), min(end, 200))
        for seq, expected in enumerate(cuts):
            with self.subTest(seq=seq):
                self.assertEqual(tuple(cdp.image(self.replica, v, seq) for v in reference), expected)

    def test_gap_duplicate_bounds_and_replica_write(self):
        self.assertEqual(cdp.write(self.source, 1, "a", 0, b"x"), 1)
        self.assertEqual(cdp.write(self.source, 1, "a", 0, b"x"), 1)
        cases = [
            (self.source, 1, "a", 0, b"y", "Conflicting"),
            (self.source, 3, "a", 0, b"x", "Expected sequence"),
            (self.source, 2, "a", 8, b"x", "outside"),
            (self.replica, 1, "a", 0, b"x", "require a source"),
        ]
        for path, seq, volume, offset, data, message in cases:
            with self.assertRaisesRegex(cdp.CDPError, message):
                cdp.write(path, seq, volume, offset, data)
        self.assertEqual(cdp.status(self.source)["durable_sequence"], 1)
        self.assertEqual(cdp.status(self.replica)["durable_sequence"], 0)

    def test_capacity_does_not_evict_history(self):
        path = self.directory / "small.db"
        cdp.init(path, {"a": 8}, budget=4)
        cdp.write(path, 1, "a", 0, b"xy")
        with self.assertRaisesRegex(cdp.CDPError, "budget"):
            cdp.write(path, 2, "a", 0, b"z")
        self.assertEqual(cdp.image(path, "a", 0), bytes(8))
        self.assertEqual(cdp.image(path, "a"), b"xy" + bytes(6))
        self.assertEqual(cdp.status(path)["retained_payload_bytes"], 4)

    def test_reject_unrelated_group_and_divergent_preimage(self):
        unrelated = self.directory / "unrelated.db"
        cdp.init(unrelated, {"a": 8})
        with self.assertRaisesRegex(cdp.CDPError, "matching"):
            cdp.replicate(unrelated, self.replica)
        cdp.write(self.source, 1, "a", 0, b"y")
        with closing(cdp.connect(self.replica)) as db, cdp.transaction(db, write=True):
            db.execute("UPDATE volume SET data=? WHERE name='a'", (b"x" + bytes(7),))
        with self.assertRaisesRegex(cdp.CDPError, "diverge"):
            cdp.replicate(self.source, self.replica)
        self.assertEqual(cdp.status(self.replica)["durable_sequence"], 0)
        self.assertEqual(cdp.image(self.replica, "a"), b"x" + bytes(7))

    def interrupted_write(self, point, role):
        helper = """
import cdp, os, signal, sys
from contextlib import contextmanager
original = cdp.transaction

@contextmanager
def interrupted(db, write=False):
    with original(db, write):
        yield
        if write and sys.argv[3] == "before":
            os.kill(os.getpid(), signal.SIGKILL)
    if write and sys.argv[3] == "after":
        os.kill(os.getpid(), signal.SIGKILL)

cdp.transaction = interrupted
if sys.argv[4] == "source":
    cdp.write(sys.argv[1], 1, "a", 0, b"abc")
else:
    cdp.replicate(sys.argv[1], sys.argv[2])
"""
        result = subprocess.run(
            [sys.executable, "-c", helper, str(self.source), str(self.replica), point, role],
            cwd=Path(cdp.__file__).parent, check=False, timeout=15,
        )
        self.assertEqual(result.returncode, -signal.SIGKILL)

    def test_source_sigkill_on_both_sides_of_commit(self):
        for point, expected in (("before", 0), ("after", 1)):
            self.interrupted_write(point, "source")
            self.assertEqual(cdp.status(self.source)["durable_sequence"], expected)
            contents = b"abc" + bytes(5) if expected else bytes(8)
            self.assertEqual(cdp.image(self.source, "a"), contents)
            self.assertEqual(cdp.image(self.source, "a", 0), bytes(8))
        self.assertEqual(cdp.write(self.source, 1, "a", 0, b"abc"), 1)

    def test_replica_sigkill_on_both_sides_of_commit(self):
        cdp.write(self.source, 1, "a", 0, b"abc")
        for point, expected in (("before", 0), ("after", 1)):
            self.interrupted_write(point, "replica")
            self.assertEqual(cdp.status(self.replica)["durable_sequence"], expected)
            contents = b"abc" + bytes(5) if expected else bytes(8)
            self.assertEqual(cdp.image(self.replica, "a"), contents)
            self.assertEqual(cdp.image(self.replica, "a", 0), bytes(8))
        self.assertEqual(cdp.replicate(self.source, self.replica), 1)

    def test_cli_export_preserves_existing_output(self):
        cli = [sys.executable, str(Path(cdp.__file__).resolve())]
        output = self.directory / "image.raw"
        args = [*cli, "export", str(self.source), "a", str(output)]
        subprocess.run(args, check=True, capture_output=True)
        self.assertEqual(output.read_bytes(), bytes(8))
        failure = subprocess.run(args, check=False, capture_output=True)
        self.assertEqual(failure.returncode, 1)
        self.assertEqual(output.read_bytes(), bytes(8))

    def test_concurrent_same_sequence_has_one_outcome(self):
        args = [sys.executable, str(Path(cdp.__file__).resolve()), "write",
                str(self.source), "1", "a", "0"]
        one = subprocess.Popen([*args, "41"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        two = subprocess.Popen([*args, "42"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        results = [process.communicate(timeout=15) for process in (one, two)]
        self.assertEqual(sorted((one.returncode, two.returncode)), [0, 1])
        self.assertTrue(any(b"Conflicting duplicate" in stderr for _, stderr in results))
        winner = b"A" if one.returncode == 0 else b"B"
        self.assertEqual(cdp.image(self.source, "a"), winner + bytes(7))


if __name__ == "__main__":
    unittest.main()
