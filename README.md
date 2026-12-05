# Motherland

Mobile-first interactive friend-group location and midpoint map with a chronological move timeline, light/dark minimal basemaps, and password protection.

All personal names, coordinates, and move history are kept out of source control and supplied at runtime via an environment variable or secret file, served exclusively through an authenticated `/api/locations` endpoint.

## Project Structure

```text
.
├── app/                   # Zero-dependency Python HTTP server & auth package
│   ├── __main__.py        # CLI entrypoint (server, --hash, --encode-locations)
│   ├── auth.py            # scrypt password hashing, HMAC sessions, rate limiter
│   ├── locations.py       # Secret loader (file / base64 / JSON) & schema validation
│   └── server.py          # Route dispatch, auth gating, safe static asset serving
├── static/                # Frontend assets (native ES modules, no bundler)
│   ├── login.html         # Public sign-in page
│   ├── map.html           # Authenticated map shell
│   ├── css/
│   │   ├── login.css      # Sign-in styling
│   │   └── map.css        # Map HUD, settings popover, timeline dock, pin styles
│   └── js/
│       ├── config.js      # Basemap URLs, center metadata, formatters
│       ├── geo.js         # Geodesic math (centroid, geometric median, minimax)
│       ├── login.js       # Sign-in theme toggle & password visibility toggle
│       ├── main.js        # App state, /api/locations bootstrap, event wiring
│       ├── map.js         # Leaflet basemap switcher, layers, pins, SVG fallback
│       └── ui.js          # Timeline ticks, bottom dock, settings, friends list
├── tests/                 # Unit & integration tests (python3 -m unittest)
├── Dockerfile
├── .env.example
└── locations.example.json
```

## Secret Configuration

Copy `.env.example` to `.env` (gitignored) and `locations.example.json` to `locations.json` (gitignored):

```bash
cp .env.example .env
chmod 600 .env
cp locations.example.json locations.json
```

1. **Generate a password hash:**
   ```bash
   python3 -m app --hash
   ```
2. **Generate a session secret:**
   ```bash
   python3 -c "import secrets; print(secrets.token_hex(32))"
   ```
3. **Provide location data (choose one):**
   - **Base64 env var** *(recommended for `.env` and CI/CD secrets)*:
     ```bash
     python3 -m app --encode-locations locations.json
     ```
     Paste the printed `LOCATIONS_JSON_B64=...` line into `.env`.
   - **Mounted secret file:** Set `LOCATIONS_FILE=/run/secrets/locations` (or `./locations.json` locally).
   - **Inline JSON:** Set `LOCATIONS_JSON='{"members":[...],"eras":[...]}'`.

## Running Locally & Testing

```bash
# Run unit & integration tests
python3 -m unittest discover -s tests -v

# Start local server
set -a; source .env; set +a
COOKIE_SECURE=false LOCATIONS_FILE=locations.json python3 -m app
```

Then visit `http://localhost:8080/map`.

## Running with Docker

```bash
docker build -t motherland .
docker run --rm -p 127.0.0.1:8080:8080 --env-file .env motherland
```
