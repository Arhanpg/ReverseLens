from __future__ import annotations

import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
ARTICLES = [
    {"slug": "source-known-article", "title": "Source-known article", "tag": "fixture"},
]


class Handler(BaseHTTPRequestHandler):
    server_version = "ConduitMiniFixture/1.0"

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/slow":
            # A deliberately bounded navigation endpoint lets the integration
            # smoke exercise cancellation during an in-flight browser request.
            time.sleep(8)
            self._send_file(ROOT / "index.html", "text/html; charset=utf-8")
            return
        if path == "/api/articles":
            body = json.dumps(ARTICLES).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if path in {"/", "/articles", "/login"}:
            self._send_file(ROOT / "index.html", "text/html; charset=utf-8")
            return
        if path.startswith("/assets/"):
            candidate = (ROOT / path.lstrip("/")).resolve()
            try:
                candidate.relative_to((ROOT / "assets").resolve())
            except ValueError:
                self.send_error(404)
                return
            if candidate.suffix == ".js":
                self._send_file(candidate, "text/javascript; charset=utf-8")
                return
        self.send_error(404)

    def do_POST(self):
        # The fixture intentionally has no state-changing API.
        self.send_error(405, "The source-known fixture is read-only.")

    def _send_file(self, path: Path, content_type: str):
        if not path.is_file():
            self.send_error(404)
            return
        body = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        # Avoid recording request contents in CI logs.
        return


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 3000), Handler).serve_forever()
