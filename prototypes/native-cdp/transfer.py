"""Export and apply bounded journal batches between isolated CDP databases."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import tempfile

import cdp

FORMAT = "native-cdp-batch/1"
MAX_RECORDS = 64
MAX_BUNDLE_BYTES = 10 * 1024 * 1024
MAX_SEQUENCE = (1 << 63) - 1


def integer(value, low, high):
    return type(value) is int and low <= value <= high


def decode(value, maximum):
    if not isinstance(value, str) or not 0 < len(value) <= maximum * 2:
        raise cdp.CDPError("Invalid batch byte field")
    data = bytes.fromhex(value)
    if data.hex() != value:
        raise cdp.CDPError("Batch byte fields must use canonical hexadecimal")
    return data


def load(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(MAX_BUNDLE_BYTES + 1)
    if len(raw) > MAX_BUNDLE_BYTES:
        raise cdp.CDPError("Journal batch exceeds 10 MiB")
    batch = json.loads(raw)
    if not isinstance(batch, dict) or batch.get("format") != FORMAT:
        raise cdp.CDPError("Unknown journal batch format")
    group = batch.get("group")
    layout = batch.get("volumes")
    budget = batch.get("budget")
    base = batch.get("base")
    base_digest = decode(batch.get("base_digest"), 32)
    entries = batch.get("entries")
    if (not isinstance(group, str) or not 1 <= len(group) <= 64
            or not isinstance(layout, dict) or not layout
            or not all(1 <= len(name) <= 64 and integer(size, 1, cdp.MAX_IMAGE_BYTES)
                       for name, size in layout.items())
            or sum(layout.values()) > cdp.MAX_GROUP_BYTES
            or not integer(budget, 1, cdp.MAX_JOURNAL_BYTES)
            or not integer(base, 0, MAX_SEQUENCE)
            or len(base_digest) != 32
            or (base == 0 and base_digest != cdp.GENESIS)
            or not isinstance(entries, list) or len(entries) > MAX_RECORDS
            or base + len(entries) > MAX_SEQUENCE):
        raise cdp.CDPError("Invalid journal batch metadata")
    records = []
    for sequence, entry in enumerate(entries, base + 1):
        if not isinstance(entry, list) or len(entry) != 4:
            raise cdp.CDPError(f"Malformed record at sequence {sequence}")
        name, offset, encoded, checksum = entry
        payload = decode(encoded, cdp.MAX_WRITE_BYTES)
        digest = decode(checksum, 32)
        if (not isinstance(name, str) or name not in layout or len(digest) != 32
                or not integer(offset, 0, layout[name] - len(payload))):
            raise cdp.CDPError(f"Invalid record at sequence {sequence}")
        records.append((name, offset, payload, digest))
    return group, layout, budget, base, base_digest, records


def digest_at(db, sequence):
    if sequence == 0:
        return cdp.GENESIS
    row = db.execute("SELECT digest FROM journal WHERE seq=?", (sequence,)).fetchone()
    if row is None:
        raise cdp.CDPError(f"Sequence {sequence} is unavailable")
    return row[0]


def pack(source, output, after=0, limit=MAX_RECORDS):
    if not integer(after, 0, MAX_SEQUENCE) or not integer(limit, 1, MAX_RECORDS):
        raise cdp.CDPError("Invalid starting sequence or batch limit")
    with closing(cdp.connect(source)) as db, cdp.transaction(db):
        group, role, budget, _ = cdp.settings(db)
        if role != "source":
            raise cdp.CDPError("Export requires a source database")
        layout = cdp.volumes(db)
        anchor = digest_at(db, after)
        rows = db.execute(
            "SELECT seq, volume, offset, payload, digest FROM journal "
            "WHERE seq > ? ORDER BY seq LIMIT ?", (after, limit)
        ).fetchall()
        current, _ = cdp.head(db)
        if (len(rows) != min(current - after, limit)
                or any(row[0] != seq for seq, row in enumerate(rows, after + 1))):
            raise cdp.CDPError("Source journal has a gap")
    batch = {"format": FORMAT, "group": group, "volumes": layout, "budget": budget,
             "base": after, "base_digest": anchor.hex(),
             "entries": [[name, offset, data.hex(), digest.hex()]
                         for _, name, offset, data, digest in rows]}
    output = Path(output)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent) as tmp:
        json.dump(batch, tmp, separators=(",", ":"))
        tmp.flush()
        os.fsync(tmp.fileno())
        os.link(tmp.name, output)
    return after + len(rows)


def init_target(target, bundle):
    group, layout, budget, base, _, _ = load(bundle)
    if base != 0:
        raise cdp.CDPError("A new replica requires a batch starting at sequence zero")
    return cdp.init(target, layout, budget, group)


def apply(target, bundle):
    group, layout, _, base, anchor, entries = load(bundle)
    with closing(cdp.connect(target)) as db, cdp.transaction(db, write=True):
        if cdp.settings(db)[:2] != (group, "replica") or cdp.volumes(db) != layout:
            raise cdp.CDPError("Batch does not match the replica group and volume layout")
        current, _ = cdp.head(db)
        if base > current or digest_at(db, base) != anchor:
            raise cdp.CDPError("Replica is missing the required base or has a divergent prefix")
        previous = anchor
        for seq, (name, offset, payload, digest) in enumerate(entries, base + 1):
            if seq <= current:
                record = db.execute(
                    "SELECT volume, offset, payload, undo, digest FROM journal WHERE seq=?",
                    (seq,),
                ).fetchone()
                if (record is None or record[:3] != (name, offset, payload)
                        or record[4] != digest
                        or cdp.record_digest(previous, seq, name, offset, payload, record[3]) != digest):
                    raise cdp.CDPError(f"Conflicting duplicate at sequence {seq}")
            else:
                cdp.append(db, seq, previous, name, offset, payload, expected=digest)
            previous = digest
        committed = max(current, base + len(entries))
    return committed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    export = commands.add_parser("pack")
    export.add_argument("source")
    export.add_argument("bundle")
    export.add_argument("--after", type=int, default=0)
    export.add_argument("--limit", type=int, default=MAX_RECORDS)
    create = commands.add_parser("init")
    create.add_argument("target")
    create.add_argument("bundle")
    receive = commands.add_parser("apply")
    receive.add_argument("target")
    receive.add_argument("bundle")
    args = parser.parse_args()
    try:
        if args.command == "pack":
            print(pack(args.source, args.bundle, args.after, args.limit))
        elif args.command == "init":
            print(init_target(args.target, args.bundle))
        else:
            print(apply(args.target, args.bundle))
    except (cdp.CDPError, OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"transfer: {error}\n")


if __name__ == "__main__":
    main()
