"""Serve journal status on localhost for the disposable lab."""
import argparse
from contextlib import closing, ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3

import cdp

WEB = Path(__file__).with_name("web")
ASSETS = {
    "/": ("index.html", "text/html"),
    "/index.html": ("index.html", "text/html"),
    "/app.js": ("app.js", "text/javascript"),
    "/style.css": ("style.css", "text/css"),
}


def read_db(path):
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    return sqlite3.connect(uri, uri=True, isolation_level=None, timeout=1)


def report(source, replica):
    with ExitStack() as stack:
        src = stack.enter_context(closing(read_db(source)))
        dst = stack.enter_context(closing(read_db(replica)))
        stack.enter_context(cdp.transaction(dst))
        stack.enter_context(cdp.transaction(src))
        group, source_role, source_budget, source_used = cdp.settings(src)
        replica_group, replica_role, replica_budget, replica_used = cdp.settings(dst)
        layout = cdp.volumes(src)
        secondary, digest = cdp.head(dst)
        primary, _ = cdp.head(src)
        prefix = src.execute("SELECT digest FROM journal WHERE seq=?", (secondary,)).fetchone()
        matching = (
            (source_role, replica_role) == ("source", "replica")
            and group == replica_group and layout == cdp.volumes(dst)
            and (secondary == 0 or prefix == (digest,))
        )
        events = dst.execute(
            "SELECT seq, volume, offset, length(payload) FROM journal ORDER BY seq DESC LIMIT 32"
        ).fetchall()
        return {
            "group": group,
            "state": ("aligned" if primary == secondary else "behind") if matching else "mismatch",
            "source": str(primary),
            "replica": str(secondary) if matching else None,
            "replica_head": str(secondary),
            "lag": str(primary - secondary) if matching else None,
            "volumes": layout,
            "source_budget": source_budget,
            "source_used": source_used,
            "replica_budget": replica_budget,
            "replica_used": replica_used,
            "history": [[str(seq), name, offset, size] for seq, name, offset, size in events],
        }


def handler_for(source, replica):
    class ConsoleHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/api/status":
                try:
                    body = json.dumps(report(source, replica)).encode()
                except (cdp.CDPError, sqlite3.Error):
                    self.send_error(503, "Journal status unavailable")
                    return
                content_type = "application/json"
            elif self.path in ASSETS:
                file, content_type = ASSETS[self.path]
                body = (WEB / file).read_bytes()
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", content_type + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

    return ConsoleHandler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    parser.add_argument("replica")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), handler_for(args.source, args.replica)) as server:
        print(f"http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
