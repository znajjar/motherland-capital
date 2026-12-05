import http.cookiejar
import json
import os
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from app.auth import hash_password
from app.locations import parse_locations_json
from app.server import create_server

EXAMPLE_PATH = Path(__file__).resolve().parent.parent / "locations.example.json"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class ServerIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        os.environ["COOKIE_SECURE"] = "false"
        self.locations = parse_locations_json(EXAMPLE_PATH.read_text(encoding="utf-8"))
        self.pw_hash = hash_password("unit-test-password")
        self.srv = create_server("127.0.0.1", 0, self.pw_hash, b"k" * 64, self.locations)
        self.port = self.srv.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.thread.start()
        self.cookies = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.cookies),
            _NoRedirect(),
        )

    def tearDown(self) -> None:
        self.srv.shutdown()
        self.srv.server_close()

    def _req(self, path: str, data: bytes | None = None):
        req = urllib.request.Request(self.base + path, data=data)
        try:
            with self.opener.open(req) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except urllib.error.HTTPError as err:
            return err.code, dict(err.headers), err.read()

    def test_public_and_protected_routes(self) -> None:
        # Healthcheck & login assets are public
        st, hdr, body = self._req("/healthz")
        self.assertEqual(st, 200)
        self.assertEqual(body, b"ok\n")
        self.assertEqual(hdr.get("Referrer-Policy"), "strict-origin-when-cross-origin")

        st, hdr, _ = self._req("/static/css/login.css")
        self.assertEqual(st, 200)
        self.assertIn("text/css", hdr.get("Content-Type", ""))

        st, hdr, _ = self._req("/static/js/login.js")
        self.assertEqual(st, 200)
        self.assertIn("application/javascript", hdr.get("Content-Type", ""))

        # Protected routes reject unauthenticated clients
        st, hdr, _ = self._req("/map")
        self.assertEqual(st, 302)
        self.assertEqual(hdr.get("Location"), "/login")

        for protected in ("/api/locations", "/static/css/map.css", "/static/js/main.js"):
            st, _, _ = self._req(protected)
            self.assertEqual(st, 401, f"expected 401 for {protected}")

        # Wrong password -> 401
        bad = urllib.parse.urlencode({"password": "nope"}).encode()
        st, _, body = self._req("/login", bad)
        self.assertEqual(st, 401)
        self.assertIn(b"Incorrect password", body)

        # Correct password -> 303 /map + session cookie
        good = urllib.parse.urlencode({"password": "unit-test-password"}).encode()
        st, hdr, _ = self._req("/login", good)
        self.assertEqual(st, 303)
        self.assertEqual(hdr.get("Location"), "/map")

        # Authenticated access to map, modular JS/CSS, and /api/locations
        st, _, body = self._req("/map")
        self.assertEqual(st, 200)
        self.assertIn(b'/static/js/main.js', body)

        for asset in (
            "/static/css/map.css",
            "/static/js/config.js",
            "/static/js/geo.js",
            "/static/js/map.js",
            "/static/js/ui.js",
            "/static/js/main.js",
        ):
            st, _, _ = self._req(asset)
            self.assertEqual(st, 200, f"expected 200 for {asset}")

        st, hdr, body = self._req("/api/locations")
        self.assertEqual(st, 200)
        self.assertEqual(hdr.get("Cache-Control"), "no-store")
        self.assertEqual(len(json.loads(body)["members"]), 3)

        # HTML direct access & path traversal blocked
        st, _, _ = self._req("/static/map.html")
        self.assertEqual(st, 404)
        st, _, _ = self._req("/static/../app/auth.py")
        self.assertEqual(st, 404)

        # Logout revokes session
        st, hdr, _ = self._req("/logout", b"")
        self.assertEqual(st, 303)
        self.assertEqual(hdr.get("Location"), "/login")
        st, _, _ = self._req("/api/locations")
        self.assertEqual(st, 401)


if __name__ == "__main__":
    unittest.main()
