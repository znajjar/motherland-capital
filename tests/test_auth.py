import time
import unittest

from app.auth import (
    RateLimiter,
    hash_password,
    make_password_fingerprint,
    make_session_token,
    verify_password,
    verify_session_token,
)


class AuthTests(unittest.TestCase):
    def test_password_hash_and_verify(self) -> None:
        pw_hash = hash_password("correct-horse-battery-staple")
        self.assertTrue(pw_hash.startswith("scrypt$"))
        self.assertTrue(verify_password("correct-horse-battery-staple", pw_hash))
        self.assertFalse(verify_password("wrong-password", pw_hash))
        self.assertFalse(verify_password("anything", "plain$bad"))

    def test_session_token_valid_tampered_expired_and_rotated(self) -> None:
        secret = b"s" * 64
        fp1 = make_password_fingerprint(secret, hash_password("pw-1"))
        fp2 = make_password_fingerprint(secret, hash_password("pw-2"))

        token = make_session_token(secret, fp1)
        self.assertTrue(verify_session_token(token, secret, fp1))
        self.assertFalse(verify_session_token(token, secret, fp2))
        self.assertFalse(verify_session_token(token + "x", secret, fp1))
        self.assertFalse(verify_session_token("malformed", secret, fp1))

        expired = make_session_token(secret, fp1, now=int(time.time()) - 40 * 86400)
        self.assertFalse(verify_session_token(expired, secret, fp1))

    def test_rate_limiter_enforces_and_clears(self) -> None:
        limiter = RateLimiter(max_fails=3, window_sec=60)
        self.assertFalse(limiter.is_limited("1.2.3.4"))
        limiter.record_failure("1.2.3.4")
        limiter.record_failure("1.2.3.4")
        self.assertFalse(limiter.is_limited("1.2.3.4"))
        limiter.record_failure("1.2.3.4")
        self.assertTrue(limiter.is_limited("1.2.3.4"))
        self.assertFalse(limiter.is_limited("5.6.7.8"))
        limiter.clear("1.2.3.4")
        self.assertFalse(limiter.is_limited("1.2.3.4"))


if __name__ == "__main__":
    unittest.main()
