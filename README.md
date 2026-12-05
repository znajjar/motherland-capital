# Motherland

Mobile-first interactive friend-group location and midpoint map with a chronological move timeline, light/dark minimal basemaps, and password protection.

All personal names, coordinates, and move history are kept out of source control and supplied at runtime via an environment variable or secret file, served exclusively through an authenticated `/api/locations` endpoint.

## Features
- **Three Midpoint Methods:** Geographic Centroid, Geometric Median (*Motherland Capital*), and Minimax (smallest enclosing circle), with live explanations inside Settings.
- **Chronological Move Timeline:** Scrub through move history to see how each relocation shifts the group center.
- **Interactive Subset Filtering:** Toggle individual members on/off to recalculate midpoints live.
- **Minimal Light & Dark Mode:** Uses Esri World Light/Dark Gray Canvas tiles with toggleable sparse neighborhood labels.
- **Password Protection:** `scrypt`-hashed shared password, 30-day HMAC-SHA256 `HttpOnly; Secure; SameSite=Lax` session cookie, and per-IP login rate limiting.

## Secret Configuration

Copy `.env.example` to `.env` (gitignored) and `locations.example.json` to `locations.json` (gitignored):

```bash
cp .env.example .env
chmod 600 .env
cp locations.example.json locations.json
```

1. **Generate a password hash:**
   ```bash
   python3 server.py --hash
   ```
2. **Generate a session secret:**
   ```bash
   python3 -c "import secrets; print(secrets.token_hex(32))"
   ```
3. **Provide location data (choose one):**
   - **Base64 env var** *(recommended for `.env` and CI/CD secrets)*:
     ```bash
     python3 server.py --encode-locations locations.json
     ```
     Paste the printed `LOCATIONS_JSON_B64=...` line into `.env`.
   - **Mounted secret file:** Set `LOCATIONS_FILE=/run/secrets/locations` (or `./locations.json` locally).
   - **Inline JSON:** Set `LOCATIONS_JSON='{"members":[...],"eras":[...]}'`.

## Running Locally

```bash
set -a; source .env; set +a
COOKIE_SECURE=false LOCATIONS_FILE=locations.json python3 server.py
```

Then visit `http://localhost:8080/map`.

## Running with Docker

```bash
docker build -t motherland .
docker run --rm -p 127.0.0.1:8080:8080 --env-file .env motherland
```
