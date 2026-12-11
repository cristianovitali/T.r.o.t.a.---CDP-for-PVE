"""nbdkit adapter for one newly created disposable CDP lab disk."""
from contextlib import closing
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cdp

API_VERSION = 2
VOLUME = "labdisk"
SIZE = cdp.MAX_IMAGE_BYTES
database = None


def init_lab(path, budget=cdp.DEFAULT_JOURNAL_BYTES):
    cdp.init(path, {VOLUME: SIZE}, budget=budget)
    with closing(cdp.connect(path)) as db, cdp.transaction(db, write=True):
        db.execute(
            "CREATE TABLE capture_event (id INTEGER PRIMARY KEY, op TEXT NOT NULL, "
            "last_seq INTEGER NOT NULL, off INTEGER, size INTEGER, fua INTEGER NOT NULL)"
        )


def config(key, value):
    global database
    if key != "db" or database is not None:
        raise ValueError("Provide one db=PATH for a fresh lab database")
    database = Path(value).resolve()


def config_complete():
    if database is None:
        raise ValueError("A lab database is required")
    with closing(cdp.connect(database)) as db, cdp.transaction(db):
        if cdp.settings(db)[1] != "source" or cdp.volumes(db) != {VOLUME: SIZE}:
            raise cdp.CDPError("Only the disposable lab disk can be exported")
        db.execute("SELECT id FROM capture_event LIMIT 1").fetchone()


def open(readonly):
    return {"readonly": readonly}


def get_size(handle):
    return SIZE


def can_write(handle):
    return not handle["readonly"]


def can_flush(handle):
    return True


def can_fua(handle):
    import nbdkit
    return nbdkit.FUA_NATIVE


def bounds(offset, count):
    if offset < 0 or count <= 0 or offset + count > SIZE:
        raise cdp.CDPError("Request is outside the lab disk")


def pread(handle, buf, offset, flags):
    bounds(offset, len(buf))
    with closing(cdp.connect(database)) as db, cdp.transaction(db):
        rowid = db.execute("SELECT rowid FROM volume WHERE name=?", (VOLUME,)).fetchone()[0]
        with db.blobopen("volume", "data", rowid, readonly=True) as disk:
            disk.seek(offset)
            buf[:] = disk.read(len(buf))


def pwrite(handle, buf, offset, flags):
    import nbdkit
    if handle["readonly"]:
        raise cdp.CDPError("Export is read-only")
    bounds(offset, len(buf))
    fua = bool(flags & nbdkit.FLAG_FUA)
    with closing(cdp.connect(database)) as db:
        db.execute("PRAGMA synchronous=EXTRA")
        with cdp.transaction(db, write=True):
            seq, digest = cdp.head(db)
            for start in range(0, len(buf), cdp.MAX_WRITE_BYTES):
                payload = bytes(buf[start:start + cdp.MAX_WRITE_BYTES])
                seq += 1
                digest = cdp.append(db, seq, digest, VOLUME, offset + start, payload)
            db.execute(
                "INSERT INTO capture_event(op,last_seq,off,size,fua) VALUES ('write',?,?,?,?)",
                (seq, offset, len(buf), fua),
            )


def flush(handle, flags):
    if handle["readonly"]:
        return
    with closing(cdp.connect(database)) as db:
        db.execute("PRAGMA synchronous=EXTRA")
        with cdp.transaction(db, write=True):
            seq, _ = cdp.head(db)
            db.execute("INSERT INTO capture_event(op,last_seq,fua) VALUES ('flush',?,0)", (seq,))
