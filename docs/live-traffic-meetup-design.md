# Design Doc: Live-Traffic Meetup Planner Subpage (`/meet`)

**Project:** Motherland  
**Route:** `/meet` *(separate authenticated subpage alongside existing `/map`)*  
**Proposed Stack:** Google Maps JS API (minimal basemap) + Mapbox Matrix API (`driving-traffic`) + Google Places API New (`searchNearby`)  
**Status:** Draft / Proposal

---

## 1. Goals & Why a Separate Subpage

### Goals
- Build a dedicated **Meetup Planner** subpage (`/meet`) that finds the best meeting area based on **live road traffic** for whichever friends are attending, and surfaces **nearby meeting spots** (cafes, restaurants, desserts) with ratings, review counts, live open status, and one-tap Google Maps links.
- Keep the existing **`/map`** page (`index.html`) **completely untouched** — Leaflet + Esri Light/Dark Gray Canvas, geometric midpoints (`Centroid`, `Motherland Capital / Median`, `Minimax`), and the chronological move timeline — with **zero Google or Mapbox API usage**.
- Stay **100% compliant with Google Maps Platform Terms of Service** by strictly isolating Google Places results onto `/meet`'s Google Maps basemap (never mixing Google Places with Leaflet/Esri).
- Stay comfortably inside **free monthly API tiers** with explicit on-demand triggers, caching, and hard quota caps.
- Keep the repository 100% free of personal data and API keys, and keep the backend lightweight (Python standard library only, minimal memory footprint).

### Why `/meet` Is Better Than a 4th Method on `/map`
1. **Zero passive quota burn:** Opening `/map` to check locations or scrub history uses **0** Google Maps JS loads, **0** Mapbox Matrix elements, and **0** Google Places requests.
2. **Cleaner ToS isolation:** Google Maps JS and Google Places live strictly on `/meet`, while `/map` stays on Leaflet + Esri Gray Canvas with zero risk of cross-basemap ToS issues.
3. **Zero regression risk on `/map`:** No need to port the move timeline, relocation arcs, or minimax circle overlays off Leaflet.
4. **Purpose-built workflow:** Planning a hangout is a distinct flow (*"Who's coming tonight? -> Optimize for average or fairest drive time -> Browse cafes/restaurants near that spot"*). Letting users pick only tonight's attendees (e.g., 5–7 friends instead of everyone) also cuts Mapbox Matrix element consumption nearly in half.

### Non-Goals
- Historical traffic analysis (timeline history stays strictly on `/map`; `/meet` always operates on current locations).
- In-app turn-by-turn navigation (users tap through to Google Maps for routing).
- Persistent storage of Google Places venue details or user reviews.

---

## 2. System Architecture

```mermaid
flowchart LR
    subgraph Client["Authenticated Browser (Shared Session + Theme)"]
        MapPage["/map (index.html)<br/>Leaflet + Esri Gray Canvas<br/>Geometric Midpoints & History<br/>(Zero Paid APIs)"]
        MeetPage["/meet (meet.html)<br/>Google Maps JS Basemap<br/>Live Traffic & Venue Finder"]
    end

    subgraph Backend["App Server (server.py)"]
        Auth["Shared Session Cookie Auth<br/>+ Per-IP Rate Limiter"]
        LocEP["GET /api/locations"]
        CfgEP["GET /api/meet/config"]
        TrafficEP["POST /api/meet/traffic-center<br/>(10m TTL Cache + Circuit Breaker)"]
        PlacesEP["POST /api/meet/places<br/>(No Persistent Storage)"]
    end

    subgraph External["External APIs (Used Only by /meet)"]
        Mapbox["Mapbox Matrix API<br/>(mapbox/driving-traffic)"]
        GPlaces["Google Places API (New)<br/>(places:searchNearby)"]
        GMapsCDN["Google Maps JS CDN"]
    end

    MapPage -->|"HTTPS (Cookie)"| Auth
    MeetPage -->|"HTTPS (Cookie)"| Auth
    Auth --> LocEP
    Auth --> CfgEP
    Auth --> TrafficEP
    Auth --> PlacesEP
    MeetPage -->|"Referrer-Restricted Key"| GMapsCDN
    TrafficEP -->|"Batched 5x5 Requests<br/>(MAPBOX_ACCESS_TOKEN)"| Mapbox
    PlacesEP -->|"Scoped FieldMask<br/>(GOOGLE_PLACES_SERVER_KEY)"| GPlaces
```

### Shared Shell & Navigation
- Both `/map` (`index.html`) and `/meet` (`meet.html`) share:
  - The same `motherland_session` cookie authentication (`/login` redirects back to the requested page via a safe relative `next` path, defaulting to `/map`).
  - The same editorial light/dark theme (`localStorage.getItem("motherland-theme")`), warm alabaster `#f4f4f1` / deep graphite `#0b0b0d` tokens, rounded-square `38px` top controls, and header emblem.
  - A compact top-bar view switcher (`Map` | `Meetup`) so switching between pages takes one tap. If Meetup API keys are not configured in `.env`, the `Meetup` link hides automatically (keeping self-hosting effortless).

---

## 3. Component Design

### 3.1 Minimal Google Maps Basemap (Exclusive to `/meet`)

- **Dynamic Maps JS API** (10,000 free map loads/month), loaded **only** when visiting `/meet`.
- **Two Separate Google Keys (Least Privilege):**
  1. `GOOGLE_MAPS_BROWSER_KEY` — returned via authenticated `GET /api/meet/config`, HTTP-referrer-restricted in Google Cloud to `https://<your-domain>/*`, and API-restricted strictly to **Maps JavaScript API**.
  2. `GOOGLE_PLACES_SERVER_KEY` — strictly server-side in `.env` (`chmod 0600`), API-restricted strictly to **Places API (New)** (and optionally IP-restricted to the host server).
- **Editorial Monochrome Styling:**
  - Two Cloud-based Map Styles (`GOOGLE_MAPS_LIGHT_ID` and `GOOGLE_MAPS_DARK_ID`) matching `/map`'s minimal Esri Gray Canvas look: desaturated alabaster/graphite surfaces, crisp road hierarchy, default Google POI clutter hidden so suggested meetup spots stand out cleanly, and a **Map labels** toggle in Settings.
- **Map Overlays on `/meet`:**
  - Active attendee markers (`AdvancedMarkerElement`, reusing `/map`'s pin style, showing live ETA badge like `12m` once calculated).
  - Live-traffic optimal center reticle (static double-ring editorial reticle matching `/map`).
  - Optional light driving spokes from each attendee to the optimal center (or selected venue).
  - Numbered suggested venue pins (`1`–`10`) that highlight and sync with the bottom sheet cards.

---

### 3.2 Live-Traffic Center Engine (Mapbox Matrix API)

Because live traffic times are discrete road-network queries rather than a smooth geometric function, the backend computes the traffic-optimal center via **candidate-set scoring**.

#### Candidate Set Generation
Given the selected $N$ attendees ($N \ge 2$):
1. **Optional curated hubs in secret `locations.json` *(recommended)*:**
   - Support an optional `"hubs": [{ "id": "...", "name": "...", "lat": ..., "lon": ... }]` array inside the secret locations JSON (e.g., 8–10 real local hangout districts/neighborhoods).
   - Scoring real neighborhoods guarantees the winning meetup point lands in an actual cafe/restaurant district rather than a highway interchange or residential cul-de-sac.
2. **Automatic fallback grid (if no `hubs` configured):**
   - Compute the Geometric Median $(lat_0, lon_0)$ of the selected attendees and generate a $3 \times 3$ grid (**9 points**) around $(lat_0, lon_0)$ spaced at $\Delta \approx 0.45 \cdot r$ (clamped to $1.0\text{–}3.5\text{ km}$), plus the Geometric Median itself ($M \le 10$ candidates).

#### Batching Around Mapbox's `driving-traffic` Limits
Mapbox's `mapbox/driving-traffic` profile enforces:
- **Max 10 total coordinates per request** (`|sources| + |destinations| <= 10`)
- **Max 30 requests / minute**
- **100,000 free matrix elements / month**

Backend tiling strategy (`server.py`):
- Partition selected attendees into chunks of $S = 5$ and candidates into chunks of $D = 5$ ($S + D = 10$ coords/request, $\le 25$ elements/request).
- Typical examples:
  - **6 attendees, 10 hubs:** $\lceil 6/5 \rceil \times \lceil 10/5 \rceil = 2 \times 2 = \mathbf{4}$ concurrent requests, $\mathbf{60}$ elements.
  - **10–11 attendees, 10 hubs:** $\lceil 11/5 \rceil \times \lceil 10/5 \rceil = 3 \times 2 = \mathbf{6}$ concurrent requests, $\mathbf{110}$ elements.
- Run chunks concurrently via Python stdlib `concurrent.futures.ThreadPoolExecutor(max_workers=4)` (~300–600 ms wall-clock).
- Ignore/penalize any candidate returning `null` duration (unreachable off-road point).

#### Scoring Objectives
Users can toggle between two fairness objectives on `/meet` (computed from the **same** Mapbox matrix response — zero extra API calls):
- **Fastest Average (`traffic_median`, default):** Minimize mean live drive time:
  $$\min_{c_j} \frac{1}{N} \sum_{i=1}^{N} t_{i,j}$$
- **Fairest Max (`traffic_minimax`):** Minimize the longest single commute:
  $$\min_{c_j} \max_{1 \le i \le N} t_{i,j}$$

Because `server.py` caches the $N \times M$ duration matrix in memory for 10 minutes, switching between **Fastest Average** and **Fairest Max** is **instant and costs 0 additional API calls**.

#### Caching & Explicit Triggering
- **Never auto-runs on page load or attendee checkbox toggles.** Runs only when the user taps **`Find Meetup Spot`** (or **`Refresh Traffic`**).
- **10-minute in-memory TTL cache** in `server.py` keyed by `tuple(sorted(attendee_ids))` (manual refresh rate-limited to once per 2 minutes).

---

### 3.3 Nearby Meeting Spot Suggestions (Google Places API New)

Once a traffic center (or user-selected hub) is ready, `/meet` fetches nearby venues via `POST /api/meet/places`.

#### Request & Response Flow
- Client sends `{ "lat": ..., "lon": ..., "category": "cafe", "radiusMeters": 1500 }`.
- Server maps `category` to strict allowlisted `includedTypes`:
  - `cafe` -> `["cafe", "coffee_shop"]`
  - `restaurant` -> `["restaurant"]`
  - `dessert` -> `["bakery", "ice_cream_shop", "dessert_shop"]`
- Server calls `POST https://places.googleapis.com/v1/places:searchNearby` with `maxResultCount: 10`, `rankPreference: "POPULARITY"`, and `radius` clamped to `500–3000 m`.

#### Strict `X-Goog-FieldMask` & Cost Control
Google bills `Nearby Search (New)` at the **highest SKU** present in `X-Goog-FieldMask`:

| Tier | `X-Goog-FieldMask` Fields | Free Monthly Cap | Overage Cost |
| :--- | :--- | :--- | :--- |
| **Pro** | `places.id`, `places.displayName`, `places.formattedAddress`, `places.location`, `places.googleMapsUri`, `places.primaryTypeDisplayName` | **5,000 req/mo** | USD 32 / 1k |
| **Enterprise** *(Recommended)* | Pro fields + `places.rating`, `places.userRatingCount`, `places.currentOpeningHours.openNow`, `places.priceLevel` | **1,000 req/mo** | USD 35 / 1k |

> [!TIP]
> Requesting **Enterprise** fields (omitting `photos` and `reviews`) gives ratings, review counts, and live "Open now" status while staying comfortably within the 1,000 free requests/month tier (~10–25x headroom for a private friend group).

#### ToS Compliance
- Zero persistent storage or long-term caching of Google Places names, ratings, or addresses in `server.py`.
- All returned venues are displayed strictly on `/meet`'s Google Map with required Google attribution intact.

---

### 3.4 Backend Routes, Files & Secrets (`server.py` + `Dockerfile`)

#### Files & Container Updates
- Add `meet.html` and update `Dockerfile` to `COPY server.py login.html index.html meet.html ./`.
- Keep zero third-party Python dependencies (`urllib.request` + `concurrent.futures` only).

#### Routes in `server.py`
| Route | Method | Auth | Behavior |
| :--- | :--- | :--- | :--- |
| `/map` | `GET` | Session cookie (`302 /login`) | Existing Leaflet + Esri geometric map (`index.html`) — **unchanged** |
| `/meet` | `GET` | Session cookie (`302 /login?next=/meet`) | New Meetup Planner subpage (`meet.html`) |
| `/api/locations` | `GET` | Session cookie (`401`) | Returns `{ members, eras }` (existing) |
| `/api/meet/config` | `GET` | Session cookie (`401`) | Returns `{ enabled, googleMapsKey, lightMapId, darkMapId, hasTraffic, hasPlaces }` |
| `/api/meet/traffic-center` | `POST` | Session cookie (`401`) | Runs batched Mapbox Matrix calculation for `memberIds`; 10m cache + daily cap |
| `/api/meet/places` | `POST` | Session cookie (`401`) | Proxies Google Places `searchNearby`; per-IP rate limit + daily cap |

#### Secret Environment Variables (`.env`, `chmod 0600`)
```ini
# Existing
PASSWORD_HASH=scrypt$...
SESSION_SECRET=...
LOCATIONS_JSON_B64=...

# New (optional — /meet hides gracefully when unset)
GOOGLE_MAPS_BROWSER_KEY=...
GOOGLE_MAPS_LIGHT_ID=...
GOOGLE_MAPS_DARK_ID=...
GOOGLE_PLACES_SERVER_KEY=...
MAPBOX_ACCESS_TOKEN=...

# Optional circuit-breaker safety caps
MAX_DAILY_TRAFFIC_CALLS=20
MAX_DAILY_PLACES_CALLS=30
```

---

## 4. Mobile UX Flow on `/meet`

```mermaid
flowchart TD
    A["Open /meet<br/>(Google Maps Minimal Basemap)"] --> B["Dock Step 1: Who's Coming?<br/>Tap friend pills (all selected by default)"]
    B --> C["Choose Category<br/>(Cafes · Restaurants · Desserts)<br/>+ Tap 'Find Meetup Spot'"]
    C --> D["POST /api/meet/traffic-center<br/>+ POST /api/meet/places"]
    D --> E["Map Shows Optimal Area +<br/>Attendee ETA Badges + Numbered Spot Pins"]
    E --> F["Bottom Sheet Tabs:<br/>1. Spots (Rated Cards + Open Now + Maps)<br/>2. Drive Times (Sorted ETAs + Avg/Max Toggle)"]
    F --> G["Tap Different Category / Refresh /<br/>Adjust Attendees -> Re-run On Demand"]
```

- **Default Landing State (Before Tapping Find):**
  - Full-bleed minimal Google Map centered on all active members' current pins.
  - Compact bottom dock showing scrollable friend toggle chips, category chips (`Cafes`, `Restaurants`, `Desserts`), and a crisp monochrome **`Find Meetup Spot`** primary button.
- **Results State:**
  - Map pans to the winning traffic area, updates each attendee pin with their live ETA (`11m`, `18m`), and drops numbered pins (`1`–`10`) for the top nearby spots.
  - Compact summary bar shows the winning area, `Avg 13 min · Max 19 min`, `Updated 2m ago` + refresh button, and an expandable sheet with two clean tabs:
    - **Spots:** Cards with Name, rating & review count, `Open` badge, distance from center, and `Maps ↗` button (tapping a card highlights its map pin).
    - **Drive Times:** Switch between **Fastest Average** and **Fairest Max** instantaneously (zero extra API calls) and see every attendee's live drive time + road distance bars.

---

## 5. Quota, Cost & Safety Guardrails

Projected monthly usage for a small private friend group (~10–12 members, ~15 outings/month):

| Service / SKU | Free Monthly Cap | Projected Usage (Subpage Only) | Safety Margin | Recommended Hard Cap |
| :--- | :--- | :--- | :--- | :--- |
| **Google Maps JS (`Dynamic Maps`)** | 10,000 loads | ~40–80 loads *(only `/meet`)* | **125x–250x** | 1,000 loads / mo |
| **Mapbox Matrix (`driving-traffic`)** | 100,000 elements | ~25–40 runs x ~85 el = **2,100–3,400 el** | **30x–45x** | 50,000 elements / mo alert |
| **Google Places (`Nearby Search Enterprise`)** | 1,000 requests | ~40–100 requests | **10x–25x** | 800 requests / mo |

### Mandatory Cloud Guardrails
1. **Google Cloud Console:** Hard daily quota caps well under the free tiers (**Maps JS API** `<= 100/day`, **Places API New** `<= 30/day`) + a USD 1 billing alert.
2. **Mapbox Dashboard:** Usage email alert well below 100k elements/month; token scoped strictly to Matrix API.
3. **Server-side circuit breaker (`server.py`):** In-memory daily request counters (`MAX_DAILY_TRAFFIC_CALLS`, `MAX_DAILY_PLACES_CALLS`) returning a clean `429` JSON error if hit.

---

## 6. Alternatives Considered

| Alternative | Pros | Cons / Why Not Chosen |
| :--- | :--- | :--- |
| **1. Add Traffic & Places directly inside `/map`** | Single page; no route switcher. | Forces migrating `/map`'s Leaflet + Esri basemap and move timeline to Google Maps, burns Google Maps JS quota on every casual `/map` visit, and clutters the minimal geometric HUD with venue cards and attendee pickers. |
| **2. All-Google on `/meet`** *(Google Maps + Google Routes Matrix Pro + Google Places)* | Single vendor; highest real-time traffic accuracy in regions with dense Google Maps/Waze usage; no 10-coord batching. | `Compute Route Matrix Pro` free cap is only **5,000 elements/month** (~45–60 runs/month vs Mapbox's ~1,000+ runs/month). Keeping the backend traffic adapter pluggable lets us swap to Google Routes later if needed. |
| **3. All-Mapbox on `/meet`** *(Mapbox GL JS + Mapbox Matrix + Mapbox Search Box)* | Single token, generous free tiers, no Google Cloud billing account. | Mapbox Search Box API **lacks star ratings, review counts, and reliable live opening hours** — the key signals for choosing a good cafe or restaurant. |
| **4. Keep Leaflet/Esri + Mapbox Traffic + Google Maps Deep-Link** | Zero Google Cloud keys or billing card; 100% free via `google.com/maps/search/cafes/@lat,lon,15z`. | Leaves the app to browse spots rather than showing interactive rated cards and venue pins inside Motherland. Remains the cleanest zero-billing fallback if Google billing is ever unwanted. |
| **5. TomTom Matrix v2 / HERE Matrix + Google Places** | TomTom handles larger matrices in one call (~20k free units/mo); HERE has strong fleet traffic. | Smaller free caps than Mapbox (20k / 2.5k vs 100k), still requires Google Maps JS basemap for Google Places, and adds a third vendor without beating Mapbox's quota or Google's traffic density. |
| **6. Self-Hosted OSRM / Valhalla + OSM Overpass** | 100% free, zero external API keys, full privacy. | **No live traffic** and OSM Overpass lacks ratings, popularity ranking, and fresh opening hours. |
| **7. Foursquare Places API on Leaflet/Esri** | Allowed on non-Google basemaps without switching to Google Maps JS. | Sparser cafe/restaurant ratings and venue freshness compared to Google Places, with a tighter Pro free tier. |

---

## 7. Phased Implementation Plan

1. **Phase 1 — Subpage Skeleton, Auth Redirect & Minimal Google Map (`/meet`):**
   - Add `/meet`, `GET /api/meet/config`, safe `next` redirect support in `/login`, and top-bar `Map | Meetup` switcher (hidden if `/meet` keys aren't configured).
   - Build `meet.html` with minimal monochrome Light/Dark Google Maps JS basemap, shared theme toggle, and attendee selection dock.
2. **Phase 2 — Mapbox Live-Traffic Engine (`POST /api/meet/traffic-center`):**
   - Implement concurrent $5 \times 5$ Mapbox Matrix batching, 10-min TTL cache, daily circuit breaker, and both **Fastest Average** and **Fairest Max** scoring (supporting optional secret `hubs` or automatic $3 \times 3$ grid).
   - Display live ETA badges on attendee pins and sorted drive-time bars in the sheet.
3. **Phase 3 — Google Places Venue Finder (`POST /api/meet/places`):**
   - Wire `places:searchNearby` with scoped `Enterprise` `FieldMask`, category chips (`Cafes`, `Restaurants`, `Desserts`), numbered Google Map pins, and interactive spot cards.

### Open Decisions Before Implementation
1. **Route slug & label:** Use `/meet` (nav label `Meetup`) or prefer `/meetup` / `/hangout`?
2. **Traffic candidate points:** Use **8–10 curated local hangout hubs** in the secret `locations.json` (recommended so the center never lands on a highway ramp) or an **automatic $3 \times 3$ grid**?
3. **Google Places detail tier:** Use **Enterprise** `FieldMask` (1,000 free reqs/mo — includes star ratings, review counts, and live "Open now") or **Pro** (5,000 free reqs/mo — name, address, and Maps link only)?
4. **Pluggable traffic adapter:** Keep the server-side traffic module behind a small interface (`TRAFFIC_PROVIDER=mapbox|google`) so switching to Google Routes Matrix Pro later is a single config change?
