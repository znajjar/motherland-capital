#!/usr/bin/env python3
"""Sokol — Lightweight password-gated server for Motherland map."""

from __future__ import annotations

import base64
import getpass
import hashlib
import hmac
import html
import json
import os
import secrets
import sys
import threading
import time
from collections import deque
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

APP_DIR = Path(__file__).resolve().parent
INDEX_HTML = (APP_DIR / "index.html").read_bytes()
LOGIN_TEMPLATE = (APP_DIR / "login.html").read_text(encoding="utf-8")

COOKIE_NAME = "motherland_session"
SESSION_TTL_SEC = 30 * 24 * 60 * 60  # 30 days
RATE_WINDOW_SEC = 10 * 60           # 10 minutes
RATE_MAX_FAILS = 10
MAX_BODY_BYTES = 4096

# Scrypt parameters (OWASP-compliant, low RAM ~16 MB per check)
SCRYPT_N = 16384
SCRYPT_R = 8
SCRYPT_P = 1


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=32,
    )
    return f"scrypt${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, salt_hex, dk_hex = stored_hash.split("$", 2)
        if scheme != "scrypt":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(dk_hex)
    except ValueError:
        return False

    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=len(expected),
    )
    return hmac.compare_digest(derived, expected)


class RateLimiter:
    def __init__(self, max_fails: int, window_sec: int) -> None:
        self.max_fails = max_fails
        self.window_sec = window_sec
        self._lock = threading.Lock()
        self._fails: dict[str, deque[float]] = {}

    def _prune(self, ip: str, now: float) -> deque[float]:
        q = self._fails.get(ip)
        if q is None:
            q = deque()
            self._fails[ip] = q
        cutoff = now - self.window_sec
        while q and q[0] < cutoff:
            q.popleft()
        return q

    def is_limited(self, ip: str) -> bool:
        now = time.monotonic()
        with self._lock:
            q = self._prune(ip, now)
            return len(q) >= self.max_fails

    def record_failure(self, ip: str) -> None:
        now = time.monotonic()
        with self._lock:
            q = self._prune(ip, now)
            q.append(now)

    def clear(self, ip: str) -> None:
        with self._lock:
            self._fails.pop(ip, None)


def make_session_token(secret: bytes, pw_fp: str, now: int | None = None) -> str:
    exp = (int(time.time()) if now is None else now) + SESSION_TTL_SEC
    payload = f"{exp}.{pw_fp}".encode("ascii")
    sig = hmac.new(secret, payload, hashlib.sha256).digest()
    return (
        base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")
        + "."
        + base64.urlsafe_b64encode(sig).decode("ascii").rstrip("=")
    )


def _b64_decode(val: str) -> bytes:
    pad = "=" * (-len(val) % 4)
    return base64.urlsafe_b64decode(val + pad)


def verify_session_token(token: str, secret: bytes, pw_fp: str) -> bool:
    try:
        payload_b64, sig_b64 = token.split(".", 1)
        payload = _b64_decode(payload_b64)
        sig = _b64_decode(sig_b64)
    except Exception:
        return False

    expected_sig = hmac.new(secret, payload, hashlib.sha256).digest()
    if not hmac.compare_digest(sig, expected_sig):
        return False

    try:
        exp_str, token_fp = payload.decode("ascii").split(".", 1)
        exp = int(exp_str)
    except Exception:
        return False

    if not hmac.compare_digest(token_fp, pw_fp):
        return False
    return exp > int(time.time())


def render_login(error_msg: str | None = None) -> bytes:
    block = (
        f'<div class="error" role="alert">{html.escape(error_msg)}</div>'
        if error_msg
        else ""
    )
    return LOGIN_TEMPLATE.replace("<!--__ERROR_BLOCK__-->", block).encode("utf-8")


def parse_locations_json(raw_text: str) -> bytes:
    data = json.loads(raw_text)
    if not isinstance(data, dict):
        raise ValueError("Locations payload must be a JSON object.")

    members = data.get("members")
    if not isinstance(members, list) or not members:
        raise ValueError("Locations payload must contain a non-empty 'members' list.")

    cleaned_members = []
    seen_ids: set[str] = set()
    for i, m in enumerate(members):
        if not isinstance(m, dict):
            raise ValueError(f"members[{i}] must be an object.")
        mid = str(m.get("id", "")).strip()
        name = str(m.get("name", "")).strip()
        if not mid or not name:
            raise ValueError(f"members[{i}] requires non-empty 'id' and 'name'.")
        if mid in seen_ids:
            raise ValueError(f"Duplicate member id: {mid!r}")
        seen_ids.add(mid)
        lat = float(m["lat"])
        lon = float(m["lon"])
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
            raise ValueError(f"members[{i}] coordinates out of range.")
        cleaned_members.append(
            {
                "id": mid,
                "name": name,
                "lat": lat,
                "lon": lon,
                "area": str(m.get("area", "")),
                "labelPos": str(m.get("labelPos", "top")),
            }
        )

    raw_eras = data.get("eras")
    cleaned_eras = []
    if isinstance(raw_eras, list) and raw_eras:
        for i, e in enumerate(raw_eras):
            if not isinstance(e, dict):
                raise ValueError(f"eras[{i}] must be an object.")
            entry: dict[str, object] = {
                "idx": i,
                "tickDay": str(e.get("tickDay", f"Step {i}")),
                "tickYr": str(e.get("tickYr", "")),
                "dateLabel": str(e.get("dateLabel", e.get("fullDate", f"Step {i}"))),
                "fullDate": str(e.get("fullDate", e.get("dateLabel", f"Step {i}"))),
                "event": str(e.get("event", "")),
                "moverId": e.get("moverId"),
            }
            if e.get("subtitle"):
                entry["subtitle"] = str(e["subtitle"])
            if entry["moverId"] is not None:
                mover_id = str(entry["moverId"])
                if mover_id not in seen_ids:
                    raise ValueError(f"eras[{i}].moverId {mover_id!r} not found in members.")
                entry["moverId"] = mover_id
                frm = e.get("from")
                if not isinstance(frm, dict):
                    raise ValueError(f"eras[{i}] with moverId requires 'from' coordinates.")
                flat = float(frm["lat"])
                flon = float(frm["lon"])
                if not (-90.0 <= flat <= 90.0 and -180.0 <= flon <= 180.0):
                    raise ValueError(f"eras[{i}].from coordinates out of range.")
                entry["from"] = {"lat": flat, "lon": flon}
            cleaned_eras.append(entry)
    else:
        cleaned_eras.append(
            {
                "idx": 0,
                "tickDay": "Current",
                "tickYr": "",
                "dateLabel": "Current positions",
                "fullDate": "Current positions",
                "event": "Current map",
                "subtitle": "Current active locations",
                "moverId": None,
            }
        )

    return json.dumps(
        {"members": cleaned_members, "eras": cleaned_eras},
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")


def load_locations_from_env() -> bytes:
    loc_file = os.environ.get("LOCATIONS_FILE", "").strip()
    if loc_file:
        raw_text = Path(loc_file).read_text(encoding="utf-8")
        return parse_locations_json(raw_text)

    loc_b64 = os.environ.get("LOCATIONS_JSON_B64", "").strip()
    if loc_b64:
        raw_text = base64.b64decode(loc_b64).decode("utf-8")
        return parse_locations_json(raw_text)

    loc_json = os.environ.get("LOCATIONS_JSON", "").strip()
    if loc_json:
        return parse_locations_json(loc_json)

    raise ValueError(
        "Missing locations secret. Set LOCATIONS_FILE, LOCATIONS_JSON_B64, or LOCATIONS_JSON."
    )


def create_server(
    host: str,
    port: int,
    password_hash: str,
    session_secret: bytes,
    locations_bytes: bytes,
) -> ThreadingHTTPServer:
    pw_fp = hmac.new(session_secret, password_hash.encode("utf-8"), hashlib.sha256).hexdigest()[:16]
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
                for k, v in extra_headers:
                    self.send_header(k, v)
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
                for k, v in extra_headers:
                    self.send_header(k, v)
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
                self._send_bytes(200, render_login(), head_only=head_only)
                return

            if path == "/map":
                if not self._is_authenticated():
                    self._redirect("/login", 302)
                    return
                self._send_bytes(200, INDEX_HTML, head_only=head_only)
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
                    render_login("Too many attempts. Please wait a few minutes and try again."),
                )
                return

            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            if length <= 0 or length > MAX_BODY_BYTES:
                self._send_bytes(400, render_login("Invalid request."))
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
            self._send_bytes(401, render_login("Incorrect password. Please try again."))

    return ThreadingHTTPServer((host, port), Handler)


def main() -> None:
    if len(sys.argv) >= 2 and sys.argv[1] == "--hash":
        pw1 = getpass.getpass("New password: ")
        if not pw1:
            sys.exit("Password cannot be empty.")
        pw2 = getpass.getpass("Confirm password: ")
        if pw1 != pw2:
            sys.exit("Passwords do not match.")
        print(f"PASSWORD_HASH={hash_password(pw1)}")
        return

    if len(sys.argv) >= 2 and sys.argv[1] == "--hash-stdin":
        pw = sys.stdin.read().rstrip("\r\n")
        if not pw:
            sys.exit("Password cannot be empty.")
        print(hash_password(pw))
        return

    if len(sys.argv) >= 3 and sys.argv[1] == "--encode-locations":
        raw_text = Path(sys.argv[2]).read_text(encoding="utf-8")
        normalized = parse_locations_json(raw_text)
        encoded = base64.b64encode(normalized).decode("ascii")
        print(f"LOCATIONS_JSON_B64={encoded}")
        return

    password_hash = os.environ.get("PASSWORD_HASH", "").strip()
    session_secret_hex = os.environ.get("SESSION_SECRET", "").strip()
    if not password_hash or not password_hash.startswith("scrypt$"):
        sys.exit("FATAL: PASSWORD_HASH env var (scrypt$...) is required.")
    if len(session_secret_hex) < 32:
        sys.exit("FATAL: SESSION_SECRET env var (>= 32 chars) is required.")

    try:
        locations_bytes = load_locations_from_env()
    except Exception as exc:
        sys.exit(f"FATAL: Failed to load locations secret: {exc}")

    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8080"))
    srv = create_server(
        host,
        port,
        password_hash,
        session_secret_hex.encode("utf-8"),
        locations_bytes,
    )
    print(f"sokol listening on http://{host}:{port}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
