"""HTTP server, route dispatch, auth gating, and safe static asset serving."""

from __future__ import annotations

import html
import os
import sys
import time
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .auth import (
    COOKIE_NAME,
    RATE_MAX_FAILS,
    RATE_WINDOW_SEC,
    SESSION_TTL_SEC,
    RateLimiter,
    make_password_fingerprint,
    make_session_token,
    verify_password,
    verify_session_token,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = (PROJECT_ROOT / "static").resolve()
MAX_BODY_BYTES = 4096

CONTENT_TYPES = {
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".svg": "image/svg+xml",
    ".json": "application/json; charset=utf-8",
}

PUBLIC_STATIC_PATHS = frozenset({
    "css/login.css",
    "js/login.js",
})


def render_login(login_template: str, error_msg: str | None = None) -> bytes:
    block = (
        f'<div class="error" role="alert">{html.escape(error_msg)}</div>'
        if error_msg
        else ""
    )
    return login_template.replace("<!--__ERROR_BLOCK__-->", block).encode("utf-8")


def resolve_static_asset(rel_path: str) -> tuple[bytes, str] | None:
    """Safely load a static asset inside STATIC_DIR, preventing path traversal."""
    if not rel_path or rel_path.startswith("/") or ".." in Path(rel_path).parts:
        return None
    candidate = (STATIC_DIR / rel_path).resolve()
    if not candidate.is_relative_to(STATIC_DIR) or not candidate.is_file():
        return None
    content_type = CONTENT_TYPES.get(candidate.suffix.lower())
    if not content_type:
        return None
    return candidate.read_bytes(), content_type


def create_server(
    host: str,
    port: int,
    password_hash: str,
    session_secret: bytes,
    locations_bytes: bytes,
) -> ThreadingHTTPServer:
    map_html = (STATIC_DIR / "map.html").read_bytes()
    login_template = (STATIC_DIR / "login.html").read_text(encoding="utf-8")
    pw_fp = make_password_fingerprint(session_secret, password_hash)
    limiter = RateLimiter(RATE_MAX_FAILS, RATE_WINDOW_SEC)
    secure_cookie = os.environ.get("COOKIE_SECURE", "true").lower() != "false"

    class Handler(BaseHTTPRequestHandler):
        server_version = "sokol"
        sys_version = ""

        def log_message(self, fmt: str, *args: object) -> None:
            sys.stdout.write(f"{self._client_ip()} - {fmt % args}\n")
            sys.stdout.flush()

        def _client_ip(self) -> str:
            cf_ip = self.headers.get("CF-Connecting-IP")
            if cf_ip:
                return cf_ip.strip()
            xff = self.headers.get("X-Forwarded-For")
            if xff:
                return xff.split(",")[0].strip()
            return self.client_address[0]

        def _is_authenticated(self) -> bool:
            raw = self.headers.get("Cookie")
            if not raw:
                return False
            jar = cookies.SimpleCookie()
            try:
                jar.load(raw)
            except cookies.CookieError:
                return False
            morsel = jar.get(COOKIE_NAME)
            if not morsel:
                return False
            return verify_session_token(morsel.value, session_secret, pw_fp)

        def _send_security_headers(self) -> None:
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
            self.send_header("X-Robots-Tag", "noindex, nofollow")
            self.send_header("Cache-Control", "no-store")

        def _send_bytes(
            self,
            status: int,
            body: bytes,
            content_type: str = "text/html; charset=utf-8",
            extra_headers: list[tuple[str, str]] | None = None,
            head_only: bool = False,
        ) -> None:
            self.send_response(status)
            self._send_security_headers()
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            if extra_headers:
                for key, value in extra_headers:
                    self.send_header(key, value)
            self.end_headers()
            if not head_only:
                self.wfile.write(body)

        def _redirect(
            self,
            location: str,
            status: int = 302,
            extra_headers: list[tuple[str, str]] | None = None,
        ) -> None:
            self.send_response(status)
            self._send_security_headers()
            self.send_header("Location", location)
            self.send_header("Content-Length", "0")
            if extra_headers:
                for key, value in extra_headers:
                    self.send_header(key, value)
            self.end_headers()

        def _cookie_header(self, value: str, max_age: int) -> str:
            parts = [
                f"{COOKIE_NAME}={value}",
                "Path=/",
                "HttpOnly",
                "SameSite=Lax",
                f"Max-Age={max_age}",
            ]
            if secure_cookie:
                parts.append("Secure")
            return "; ".join(parts)

        def _handle_get_or_head(self, head_only: bool) -> None:
            path = urlparse(self.path).path

            if path == "/healthz":
                self._send_bytes(200, b"ok\n", "text/plain; charset=utf-8", head_only=head_only)
                return

            if path in ("/", "/map/"):
                self._redirect("/map", 302)
                return

            if path == "/login":
                if self._is_authenticated():
                    self._redirect("/map", 302)
                    return
                self._send_bytes(200, render_login(login_template), head_only=head_only)
                return

            if path.startswith("/static/"):
                rel = path.removeprefix("/static/")
                if rel not in PUBLIC_STATIC_PATHS and not self._is_authenticated():
                    self._send_bytes(
                        401,
                        b"Unauthorized\n",
                        "text/plain; charset=utf-8",
                        head_only=head_only,
                    )
                    return
                asset = resolve_static_asset(rel)
                if not asset or rel.endswith(".html"):
                    self._send_bytes(404, b"Not Found\n", "text/plain; charset=utf-8", head_only=head_only)
                    return
                body, content_type = asset
                self._send_bytes(200, body, content_type, head_only=head_only)
                return

            if path == "/map":
                if not self._is_authenticated():
                    self._redirect("/login", 302)
                    return
                self._send_bytes(200, map_html, head_only=head_only)
                return

            if path == "/api/locations":
                if not self._is_authenticated():
                    self._send_bytes(
                        401,
                        b'{"error":"Unauthorized"}\n',
                        "application/json; charset=utf-8",
                        head_only=head_only,
                    )
                    return
                self._send_bytes(
                    200,
                    locations_bytes,
                    "application/json; charset=utf-8",
                    head_only=head_only,
                )
                return

            self._send_bytes(404, b"Not Found\n", "text/plain; charset=utf-8", head_only=head_only)

        def do_GET(self) -> None:
            self._handle_get_or_head(head_only=False)

        def do_HEAD(self) -> None:
            self._handle_get_or_head(head_only=True)

        def do_POST(self) -> None:
            path = urlparse(self.path).path

            if path == "/logout":
                self._redirect(
                    "/login",
                    303,
                    [("Set-Cookie", self._cookie_header("", 0))],
                )
                return

            if path != "/login":
                self._send_bytes(404, b"Not Found\n", "text/plain; charset=utf-8")
                return

            ip = self._client_ip()
            if limiter.is_limited(ip):
                self._send_bytes(
                    429,
                    render_login(
                        login_template,
                        "Too many attempts. Please wait a few minutes and try again.",
                    ),
                )
                return

            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            if length <= 0 or length > MAX_BODY_BYTES:
                self._send_bytes(400, render_login(login_template, "Invalid request."))
                return

            body = self.rfile.read(length).decode("utf-8", errors="replace")
            fields = parse_qs(body, keep_blank_values=True)
            password = fields.get("password", [""])[0]

            if password and verify_password(password, password_hash):
                limiter.clear(ip)
                token = make_session_token(session_secret, pw_fp)
                self._redirect(
                    "/map",
                    303,
                    [("Set-Cookie", self._cookie_header(token, SESSION_TTL_SEC))],
                )
                return

            limiter.record_failure(ip)
            time.sleep(0.25)
            self._send_bytes(
                401,
                render_login(login_template, "Incorrect password. Please try again."),
            )

    return ThreadingHTTPServer((host, port), Handler)
