"""CLI entrypoint for running Motherland or generating secrets."""

from __future__ import annotations

import base64
import getpass
import os
import sys
from pathlib import Path

from .auth import hash_password
from .locations import load_locations_from_env, parse_locations_json
from .server import create_server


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
