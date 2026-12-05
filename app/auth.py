"""Password hashing, signed session tokens, and per-IP rate limiting."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
import time
from collections import deque

COOKIE_NAME = "motherland_session"
SESSION_TTL_SEC = 30 * 24 * 60 * 60  # 30 days
RATE_WINDOW_SEC = 10 * 60           # 10 minutes
RATE_MAX_FAILS = 10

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


def _b64_decode(val: str) -> bytes:
    pad = "=" * (-len(val) % 4)
    return base64.urlsafe_b64decode(val + pad)


def make_password_fingerprint(secret: bytes, password_hash: str) -> str:
    return hmac.new(secret, password_hash.encode("utf-8"), hashlib.sha256).hexdigest()[:16]


def make_session_token(secret: bytes, pw_fp: str, now: int | None = None) -> str:
    exp = (int(time.time()) if now is None else now) + SESSION_TTL_SEC
    payload = f"{exp}.{pw_fp}".encode("ascii")
    sig = hmac.new(secret, payload, hashlib.sha256).digest()
    return (
        base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")
        + "."
        + base64.urlsafe_b64encode(sig).decode("ascii").rstrip("=")
    )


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


class RateLimiter:
    """Sliding-window per-IP failure counter."""

    def __init__(self, max_fails: int = RATE_MAX_FAILS, window_sec: int = RATE_WINDOW_SEC) -> None:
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
            return len(self._prune(ip, now)) >= self.max_fails

    def record_failure(self, ip: str) -> None:
        now = time.monotonic()
        with self._lock:
            self._prune(ip, now).append(now)

    def clear(self, ip: str) -> None:
        with self._lock:
            self._fails.pop(ip, None)
