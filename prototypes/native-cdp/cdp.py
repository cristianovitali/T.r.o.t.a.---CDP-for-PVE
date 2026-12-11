"""Small, file-backed CDP reference model for disposable data."""
import argparse
from contextlib import closing, contextmanager
import hashlib
import json
from pathlib import Path
import sqlite3
import struct
import sys
import uuid

MAX_IMAGE_BYTES = 4 * 1024 * 1024
MAX_GROUP_BYTES = 16 * 1024 * 1024
MAX_WRITE_BYTES = 64 * 1024
DEFAULT_JOURNAL_BYTES = 32 * 1024 * 1024
MAX_JOURNAL_BYTES = 128 * 1024 * 1024
GENESIS = bytes(32)
SCHEMA = (
    "CREATE TABLE config (id INTEGER PRIMARY KEY CHECK(id=1), "
    "group_id TEXT NOT NULL, role TEXT NOT NULL, budget INTEGER NOT NULL, "
    "used INTEGER NOT NULL DEFAULT 0)",
    "CREATE TABLE volume (name TEXT NOT NULL UNIQUE, data BLOB NOT NULL)",
    "CREATE TABLE journal (seq INTEGER PRIMARY KEY, volume TEXT NOT NULL, "
    "offset INTEGER NOT NULL, payload BLOB NOT NULL, undo BLOB NOT NULL, "
    "digest BLOB NOT NULL)",
)


class CDPError(Exception):
    pass


def connect(path, create=False):
    mode = "rwc" if create else "rw"
    db = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode={mode}", uri=True,
                         isolation_level=None, timeout=5)
    try:
        db.execute("PRAGMA synchronous=FULL")
        return db
    except BaseException:
        db.close()
        raise


@contextmanager
def transaction(db, write=False):
    db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


def settings(db):
    config = db.execute("SELECT group_id, role, budget, used FROM config").fetchone()
    if config is None:
        raise CDPError("Missing CDP configuration")
    return config


def volumes(db):
    return dict(db.execute("SELECT name, length(data) FROM volume ORDER BY name"))


def init(path, layout, budget=DEFAULT_JOURNAL_BYTES, group_id=None):
    if not layout or sum(layout.values()) > MAX_GROUP_BYTES:
        raise CDPError("Group must contain 1 byte to 16 MiB")
    for name, size in layout.items():
        if not name or len(name) > 64 or not 0 < size <= MAX_IMAGE_BYTES:
            raise CDPError("Volume names need 1–64 characters and sizes need 1 byte to 4 MiB")
    if not 0 < budget <= MAX_JOURNAL_BYTES:
        raise CDPError("Journal budget must be between 1 byte and 128 MiB")
    path = Path(path)
    with path.open("xb"):
        pass
    with closing(connect(path, create=True)) as db, transaction(db, write=True):
        for statement in SCHEMA:
            db.execute(statement)
        role = "replica" if group_id else "source"
        group_id = group_id or str(uuid.uuid4())
        db.execute("INSERT INTO config (id, group_id, role, budget) VALUES (1, ?, ?, ?)",
                   (group_id, role, budget))
        db.executemany("INSERT INTO volume VALUES (?, zeroblob(?))", layout.items())
    return group_id


def init_replica(path, source):
    with closing(connect(source)) as db, transaction(db):
        group, role, budget, _ = settings(db)
        if role != "source":
            raise CDPError("Replica must be initialized from a source")
        return init(path, volumes(db), budget, group)


def head(db):
    return db.execute("SELECT seq, digest FROM journal ORDER BY seq DESC LIMIT 1").fetchone() or (0, GENESIS)


def record_digest(previous, seq, name, offset, payload, undo):
    label = name.encode()
    metadata = struct.pack(">QQQQ", seq, offset, len(label), len(payload))
    return hashlib.sha256(previous + metadata + label + payload + undo).digest()


def append(db, seq, previous, name, offset, payload, expected=None):
    if not 0 < len(payload) <= MAX_WRITE_BYTES or offset < 0:
        raise CDPError("Writes need 1 byte to 64 KiB and a non-negative offset")
    volume = db.execute("SELECT rowid, length(data) FROM volume WHERE name=?", (name,)).fetchone()
    if volume is None or offset + len(payload) > volume[1]:
        raise CDPError("Write is outside the addressed volume")
    _, _, budget, used = settings(db)
    # Budget counts retained DO and UNDO payload; database pages need extra space.
    cost = 2 * len(payload)
    if used + cost > budget:
        raise CDPError("Retained journal budget exhausted")
    with db.blobopen("volume", "data", volume[0]) as disk:
        disk.seek(offset)
        undo = disk.read(len(payload))
        digest = record_digest(previous, seq, name, offset, payload, undo)
        if expected is not None and digest != expected:
            raise CDPError(f"Replica contents diverge at sequence {seq}")
        disk.seek(offset)
        disk.write(payload)
    db.execute("INSERT INTO journal VALUES (?, ?, ?, ?, ?, ?)",
               (seq, name, offset, payload, undo, digest))
    db.execute("UPDATE config SET used = used + ? WHERE id=1", (cost,))
    return digest


def write(path, seq, name, offset, payload):
    if seq < 1 or seq > (1 << 63) - 1:
        raise CDPError("Sequence must be a positive SQLite integer")
    with closing(connect(path)) as db, transaction(db, write=True):
        if settings(db)[1] != "source":
            raise CDPError("Direct writes require a source")
        current, previous = head(db)
        if seq <= current:
            existing = db.execute("SELECT volume, offset, payload FROM journal WHERE seq=?",
                                  (seq,)).fetchone()
            if existing != (name, offset, payload):
                raise CDPError(f"Conflicting duplicate at sequence {seq}")
            return current
        if seq != current + 1:
            raise CDPError(f"Expected sequence {current + 1}, got {seq}")
        append(db, seq, previous, name, offset, payload)
        return seq


def replicate(source, target, limit=None):
    if limit is not None and limit < 1:
        raise CDPError("Replication limit must be positive")
    with closing(connect(source)) as src, closing(connect(target)) as dst, transaction(src):
        source_group, source_role, _, _ = settings(src)
        if settings(dst)[:2] != (source_group, "replica") or source_role != "source":
            raise CDPError("Replication requires a matching source and replica")
        source_seq, _ = head(src)
        # One destination transaction per write. Only returned/committed prefixes are acknowledged.
        applied = 0
        while True:
            with transaction(dst, write=True):
                seq, previous = head(dst)
                prefix = src.execute("SELECT digest FROM journal WHERE seq=?", (seq,)).fetchone()
                if seq and (prefix is None or prefix[0] != previous):
                    raise CDPError("Replica journal prefix differs from source")
                if seq == source_seq or applied == limit:
                    return seq
                entry = src.execute("SELECT volume, offset, payload, digest FROM journal WHERE seq=?",
                                    (seq + 1,)).fetchone()
                if entry is None:
                    raise CDPError(f"Source journal gap at sequence {seq + 1}")
                append(dst, seq + 1, previous, *entry)
            applied += 1


def image(path, name, seq=None):
    with closing(connect(path)) as db, transaction(db):
        current, _ = head(db)
        seq = current if seq is None else seq
        if not 0 <= seq <= current:
            raise CDPError(f"Recovery cut must be between 0 and {current}")
        volume = db.execute("SELECT data FROM volume WHERE name=?", (name,)).fetchone()
        if volume is None:
            raise CDPError(f"Unknown volume: {name}")
        data = bytearray(volume[0])
        for offset, undo in db.execute(
            "SELECT offset, undo FROM journal WHERE seq > ? AND volume=? ORDER BY seq DESC",
            (seq, name),
        ):
            data[offset:offset + len(undo)] = undo
        return bytes(data)


def status(path):
    with closing(connect(path)) as db, transaction(db):
        group, role, budget, used = settings(db)
        seq, digest = head(db)
        return {"group": group, "role": role, "durable_sequence": seq,
                "digest": digest.hex(), "retained_payload_bytes": used,
                "payload_budget_bytes": budget, "volumes": volumes(db)}


def parse_layout(items):
    layout = {}
    for item in items:
        name, sep, size = item.partition("=")
        if not sep or name in layout:
            raise CDPError("Volumes must have distinct NAME=SIZE entries")
        layout[name] = int(size)
    return layout


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("init")
    create.add_argument("db")
    create.add_argument("volumes", nargs="+", metavar="NAME=BYTES")
    create.add_argument("--journal-bytes", type=int, default=DEFAULT_JOURNAL_BYTES)
    replica = commands.add_parser("init-replica")
    replica.add_argument("db")
    replica.add_argument("source")
    mutate = commands.add_parser("write")
    mutate.add_argument("db")
    mutate.add_argument("seq", type=int)
    mutate.add_argument("volume")
    mutate.add_argument("offset", type=int)
    mutate.add_argument("hex_data")
    sync = commands.add_parser("replicate")
    sync.add_argument("source")
    sync.add_argument("replica")
    sync.add_argument("--limit", type=int)
    export = commands.add_parser("export")
    export.add_argument("db")
    export.add_argument("volume")
    export.add_argument("output", type=Path)
    export.add_argument("--seq", type=int)
    show = commands.add_parser("status")
    show.add_argument("db")
    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            print(init(args.db, parse_layout(args.volumes), args.journal_bytes))
        elif args.command == "init-replica":
            print(init_replica(args.db, args.source))
        elif args.command == "write":
            print(write(args.db, args.seq, args.volume, args.offset, bytes.fromhex(args.hex_data)))
        elif args.command == "replicate":
            print(replicate(args.source, args.replica, args.limit))
        elif args.command == "export":
            data = image(args.db, args.volume, args.seq)
            with args.output.open("xb") as stream:
                stream.write(data)
        else:
            print(json.dumps(status(args.db), indent=2))
    except (CDPError, OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"cdp: {error}\n")


if __name__ == "__main__":
    main()
