"""Drive a disposable nbdkit export with qemu-io and verify recorded payloads."""
import argparse
from contextlib import closing
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

import cdp
import nbd_capture as capture


def preflight():
    versions = {"qemu-io": ["--version"], "nbdkit": ["--version"]}
    missing = []
    for command, args in versions.items():
        if not shutil.which(command):
            print(f"{command}: ASSENTE")
            missing.append(command)
            continue
        result = subprocess.run([command, *args], capture_output=True, text=True, timeout=5)
        print((result.stdout or result.stderr).split("\n")[0])
        if result.returncode:
            missing.append(command)
    if "nbdkit" not in missing:
        result = subprocess.run(
            ["nbdkit", "python", "--dump-plugin"], capture_output=True, text=True, timeout=5,
        )
        print(f"Plugin Python nbdkit: {'OK' if result.returncode == 0 else 'NON VERIFICATO'}")
        if result.returncode:
            missing.append("nbdkit python")
    return missing


def check(database):
    with closing(cdp.connect(database)) as db, cdp.transaction(db):
        rows = db.execute(
            "SELECT op,last_seq,off,size,fua FROM capture_event ORDER BY id"
        ).fetchall()
    expected = [("write", 1, 0, 8192, 0), ("flush", 1, None, None, 0), ("write", 2, 4096, 4096, 1)]
    if rows[:3] != expected or any(row[0] != "flush" or row[1] != 2 for row in rows[3:]):
        raise cdp.CDPError(f"Unexpected write, flush or FUA trace: {rows}")
    original = b"A" * 8192 + bytes(capture.SIZE - 8192)
    final = b"A" * 4096 + b"B" * 4096 + bytes(capture.SIZE - 8192)
    if (cdp.image(database, capture.VOLUME, 0) != bytes(capture.SIZE)
            or cdp.image(database, capture.VOLUME, 1) != original
            or cdp.image(database, capture.VOLUME) != final):
        raise cdp.CDPError("Historical images differ from the expected full disk bytes")


def run(parent):
    work = Path(tempfile.mkdtemp(prefix="cdp-io-", dir=parent))
    print(work, flush=True)
    db = work / "capture.db"
    capture.init_lab(db)
    with tempfile.TemporaryDirectory(prefix="cdpn-") as sockets:
        sock = Path(sockets) / "d.sock"
        plugin = Path(capture.__file__).resolve()
        with (work / "nbdkit.log").open("wb") as log:
            server = subprocess.Popen(
                ["nbdkit", "-f", "-t", "1", "-U", str(sock), "python", str(plugin), f"db={db}"],
                stdout=log, stderr=subprocess.STDOUT,
            )
            try:
                deadline = time.monotonic() + 10
                while not sock.is_socket() and server.poll() is None and time.monotonic() < deadline:
                    time.sleep(0.05)
                if not sock.is_socket() or server.poll() is not None:
                    raise cdp.CDPError(f"nbdkit startup failed; see {work / 'nbdkit.log'}")
                subprocess.run(
                    ["qemu-io", "-f", "raw", "-c", "write -P 0x41 0 8192", "-c", "flush",
                     "-c", "write -f -P 0x42 4096 4096", "-c", "read -P 0x41 0 4096",
                     "-c", "read -P 0x42 4096 4096", f"nbd+unix://?socket={sock}"],
                    check=True, timeout=20,
                )
            finally:
                if server.poll() is None:
                    server.terminate()
                    try:
                        server.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        server.kill()
                        server.wait()
    check(db)
    print("OK: write, FLUSH, FUA and full images at cuts 0, 1 and 2")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("parent", type=Path, default=Path.cwd(), nargs="?")
    args = parser.parse_args()
    if preflight():
        parser.exit(2, "Dipendenze mancanti o non verificate. Nessun disco aperto.\n")
    if not args.preflight:
        try:
            run(args.parent.resolve())
        except (OSError, cdp.CDPError, subprocess.SubprocessError) as error:
            parser.exit(1, f"io_lab: {error}\n")


if __name__ == "__main__":
    main()
