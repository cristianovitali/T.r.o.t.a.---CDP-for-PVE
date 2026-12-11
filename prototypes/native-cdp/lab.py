"""Run a repeatable, disposable journal and batch replica demonstration."""
import argparse
from pathlib import Path
import tempfile

import cdp
import transfer


def run(root):
    source = root / "source.db"
    replica = root / "replica.db"
    first = root / "first.json"
    second = root / "second.json"
    cdp.init(source, {"disk0": 16, "disk1": 16})
    cdp.write(source, 1, "disk0", 0, b"ABCD")
    cdp.write(source, 2, "disk0", 2, b"xy")
    cdp.write(source, 3, "disk1", 0, b"12")

    transfer.pack(source, first, limit=1)
    transfer.init_target(replica, first)
    first_ack = transfer.apply(replica, first)
    transfer.pack(source, second, after=first_ack)
    last_ack = transfer.apply(replica, second)
    retry_ack = transfer.apply(replica, second)

    cut = cdp.image(replica, "disk0", 1)
    latest = cdp.image(replica, "disk0")
    second_disk = cdp.image(replica, "disk1")
    if (first_ack, last_ack, retry_ack, cut[:4], latest[:4], second_disk[:2]) != (
        1, 3, 3, b"ABCD", b"ABxy", b"12"
    ):
        raise cdp.CDPError("Recovered bytes or committed sequences differ from the expected results")
    (root / "at-1.raw").write_bytes(cut)
    (root / "latest.raw").write_bytes(latest)
    print("OK: 1 -> 3; retry -> 3; disk0 ABCD / ABxy; disk1 12")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parent", type=Path, nargs="?", default=Path.cwd())
    args = parser.parse_args()
    root = Path(tempfile.mkdtemp(prefix="cdp-batch-", dir=args.parent.resolve()))
    print(root, flush=True)
    run(root)


if __name__ == "__main__":
    main()
