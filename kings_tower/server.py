"""The page the window draws, and the view-only page for a phone.

The server is read-only: it serves files and JSON, and accepts a form POST for
the PIN and for logout. No route changes a plan, a record or a setting. The PIN
lives only in the config file on this computer.
"""

from __future__ import annotations

import hmac
import json
import secrets
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from kings_tower import config, view

COOKIE = "kt_session"
MAX_FAILS = 6
FAIL_WINDOW = 60.0
MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".webmanifest": "application/manifest+json",
}

LOGIN_PAGE = """<!DOCTYPE html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Kings Tower</title>
<style>
:root { color-scheme: dark; }
body { margin:0; min-height:100vh; display:grid; place-items:center;
  background: radial-gradient(120% 90% at 50% 0%, #131a26 0%, #080a0f 60%, #05060a 100%);
  color:#eef1f6; font:16px/1.5 -apple-system, "Segoe UI", Roboto, Helvetica, sans-serif; }
form { width:min(360px,90vw); padding:28px; border-radius:20px; border:1px solid #ffffff1f;
  background:#0d1119cc; box-shadow:0 24px 60px #000000aa; }
.eyebrow { font-size:11px; letter-spacing:.28em; color:#c9a24d; text-transform:uppercase; }
h1 { margin:6px 0 4px; font-size:22px; letter-spacing:.06em; }
p { margin:0 0 18px; color:#93a0b4; font-size:14px; }
input { width:100%; box-sizing:border-box; padding:14px; font-size:22px; letter-spacing:.35em;
  text-align:center; background:#070a0f; color:#eef1f6; border:1px solid #ffffff26;
  border-radius:12px; font-variant-numeric:tabular-nums; }
button { width:100%; min-height:48px; margin-top:14px; border-radius:12px; cursor:pointer;
  background:#c9a24d; color:#0b0d12; border:0; font-size:14px; letter-spacing:.18em;
  text-transform:uppercase; font-weight:600; }
.error { color:#e0736b; font-size:13px; margin-top:12px; }
.note { margin-top:16px; font-size:12px; color:#6f7d92; }
</style></head><body>
<form method="post" action="/login">
  <div class="eyebrow">Kings Tower</div>
  <h1>View-only page</h1>
  <p>Enter the PIN shown on the computer.</p>
  <input name="pin" inputmode="numeric" autocomplete="one-time-code" autofocus maxlength="12">
  <button type="submit">Open</button>
  {{ERROR}}
  <div class="note">This page cannot trade or change anything.</div>
</form>
</body></html>
"""


def request_body_limit(header, cap: int = 4096) -> int:
    """How many bytes to read from a login. Junk and negative sizes read nothing."""
    if header is None:
        return 0
    text = str(header).strip()
    if not text:
        return 0
    try:
        length = int(text)
    except ValueError:
        return 0
    if length < 0:
        return 0
    return min(length, cap)


def login_page(error: str = "") -> bytes:
    block = f'<div class="error">{error}</div>' if error else ""
    return LOGIN_PAGE.replace("{{ERROR}}", block).encode("utf-8")


def lan_address(bind: str) -> str:
    """The address a phone should use. Falls back to loopback."""
    if bind and bind != "0.0.0.0":
        return bind
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("192.0.2.1", 9))  # documentation range: no packet leaves
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


class App:
    """A small server around one view builder."""

    def __init__(self, settings, *, host: str = "127.0.0.1", port: int = 0,
                 allow_query_pin: bool = False, builder=None, pin: str | None = None):
        self.settings = settings
        self.host = host
        self.port = int(port)
        self.allow_query_pin = allow_query_pin
        self.pin = pin or getattr(settings.share, "pin", "") or config.new_pin()
        self.secret = secrets.token_bytes(16)
        self.builder = builder or (lambda: view.build(self.settings))
        self.failures: dict[str, list[float]] = {}
        self.httpd: ThreadingHTTPServer | None = None
        self.thread: threading.Thread | None = None

    # ------------------------------------------------------------------ auth
    def token(self) -> str:
        return hmac.new(self.secret, b"kings-tower-session", "sha256").hexdigest()

    def check_pin(self, value: str) -> bool:
        return bool(value) and hmac.compare_digest(str(value), str(self.pin))

    def authorized(self, cookie_header: str) -> bool:
        for part in (cookie_header or "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == COOKIE and value:
                return hmac.compare_digest(value, self.token())
        return False

    def throttled(self, ip: str) -> bool:
        now = time.time()
        recent = [stamp for stamp in self.failures.get(ip, []) if now - stamp < FAIL_WINDOW]
        self.failures[ip] = recent
        return len(recent) >= MAX_FAILS

    def note_failure(self, ip: str) -> None:
        self.failures.setdefault(ip, []).append(time.time())

    # ------------------------------------------------------------------ server
    def start(self) -> "App":
        self.httpd = ThreadingHTTPServer((self.host, self.port), make_handler(self))
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, name="kings-tower-http",
                                       daemon=True)
        self.thread.start()
        return self

    def stop(self) -> None:
        if self.httpd is not None:
            self.httpd.shutdown()
            self.httpd.server_close()
            self.httpd = None
        self.thread = None

    def url(self, pin: bool = False) -> str:
        base = f"http://{lan_address(self.host)}:{self.port}/"
        return base + (f"?pin={self.pin}" if pin else "")

    # ------------------------------------------------------------------ views
    def public_view(self) -> dict:
        return view.public(self.builder())


def make_handler(app: App):
    web = config.web_dir()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "KingsTower"

        def log_message(self, fmt: str, *args) -> None:
            return

        # -------------------------------------------------------------- helpers
        def _send(self, code: int, body: bytes, content_type: str,
                  extra: list[tuple[str, str]] | None = None) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                             "script-src 'self'; img-src 'self' data:; frame-ancestors 'none'")
            for name, value in extra or []:
                self.send_header(name, value)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, code: int, payload: dict) -> None:
            self._send(code, json.dumps(payload).encode("utf-8"), "application/json")

        def _login_cookie(self) -> tuple[str, str]:
            return ("Set-Cookie",
                    f"{COOKIE}={app.token()}; Path=/; HttpOnly; SameSite=Strict")

        def _file(self, name: str) -> None:
            target = (web / name).resolve()
            if web.resolve() not in target.parents and target != web.resolve():
                self._send(404, b"not found", "text/plain; charset=utf-8")
                return
            if not target.is_file():
                self._send(404, b"not found", "text/plain; charset=utf-8")
                return
            mime = MIME.get(target.suffix.lower(), "application/octet-stream")
            self._send(200, target.read_bytes(), mime)

        def _authorized(self) -> bool:
            return app.authorized(self.headers.get("Cookie") or "")

        def _refuse(self) -> None:
            if self.path.startswith("/api/"):
                self._json(401, {"ok": False, "error": "PIN required"})
            else:
                self._send(401, login_page(), "text/html; charset=utf-8")

        # -------------------------------------------------------------- routes
        def do_HEAD(self):  # noqa: N802
            self.do_GET()

        def do_GET(self):  # noqa: N802
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            if path == "/health":
                self._json(200, {"ok": True, "app": "kings-tower"})
                return
            if path == "/login":
                self._send(200, login_page(), "text/html; charset=utf-8")
                return
            if path == "/logout":
                self._send(303, b"", "text/plain; charset=utf-8",
                           [("Location", "/"), ("Set-Cookie", f"{COOKIE}=; Path=/; Max-Age=0")])
                return
            if app.allow_query_pin and path == "/":
                offered = (parse_qs(parsed.query).get("pin") or [""])[0]
                if app.check_pin(offered):
                    self._send(303, b"", "text/plain; charset=utf-8",
                               [("Location", "/"), self._login_cookie()])
                    return
            if not self._authorized():
                self._refuse()
                return
            if path.startswith("/assets/"):
                self._file(path[len("/assets/"):])
                return
            if path == "/api/state":
                self._json(200, app.public_view())
                return
            if path == "/":
                self._file("index.html")
                return
            self._send(404, b"not found", "text/plain; charset=utf-8")

        def do_POST(self):  # noqa: N802
            parsed = urlparse(self.path)
            if unquote(parsed.path) != "/login":
                self._json(405, {"ok": False, "error": "read only"})
                return
            ip = self.client_address[0]
            if app.throttled(ip):
                self._send(429, login_page("Too many tries. Wait one minute."),
                           "text/html; charset=utf-8")
                return
            length = request_body_limit(self.headers.get("Content-Length"))
            raw = self.rfile.read(length).decode("utf-8", "replace")
            offered = (parse_qs(raw).get("pin") or [""])[0].strip()
            if app.check_pin(offered):
                self._send(303, b"", "text/plain; charset=utf-8",
                           [("Location", "/"), self._login_cookie()])
                return
            app.note_failure(ip)
            self._send(401, login_page("That PIN is not right."), "text/html; charset=utf-8")

        def do_PUT(self):  # noqa: N802
            self._json(405, {"ok": False, "error": "read only"})

        do_DELETE = do_PUT
        do_PATCH = do_PUT

    return Handler
