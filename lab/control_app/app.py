"""SUYANGJE control app: the same code runs as policy-off (A) or hardened (B).

Standard library only. Holds no real data, accepts GET only and changes no state.
For the isolated local lab; never deploy it.
"""

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

HARDENED = os.environ.get("LAB_PROFILE", "A").upper() == "B"
CONFIGURATION_VERSION = "control-b-0.1.0" if HARDENED else "control-a-0.1.0"
# Synthetic markers, not secrets.
DIAG_MARKER = "SUYANGJE-LAB-DIAG-MARKER-01"
PROTECTED_MARKER = "SUYANGJE-LAB-PROTECTED-MARKER-01"


def quantity_is_valid(raw: str) -> bool:
    """Documented rule: an integer from 1 to 100."""
    return raw.isascii() and raw.isdigit() and 1 <= int(raw) <= 100


def route(path: str, query: dict[str, list[str]]) -> tuple[int, dict]:
    if path == "/health":
        return 200, {"status": "ok", "configuration_version": CONFIGURATION_VERSION}
    if path == "/":
        return 200, {"app": "suyangje-control-app"}
    if path == "/diagnostics/sample-error":
        body = {"error": "sample_error"}
        if not HARDENED:
            body["diagnostic"] = DIAG_MARKER
        return 400, body
    if path == "/validate":
        raw = query.get("quantity", [""])[0]
        accepted = quantity_is_valid(raw) if HARDENED else True
        return (200 if accepted else 422), {"accepted": accepted}
    if path == "/protected/status":
        if HARDENED:
            return 401, {"error": "authentication_required"}
        return 200, {"state": PROTECTED_MARKER}
    return 404, {"error": "not_found"}


class Handler(BaseHTTPRequestHandler):
    server_version = "control-app"
    sys_version = ""

    def do_GET(self) -> None:
        url = urlsplit(self.path)
        status, body = route(url.path, parse_qs(url.query))
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        if HARDENED:
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_: object) -> None:
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()  # container-internal
