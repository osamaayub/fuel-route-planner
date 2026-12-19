# ⛽ Fuel Route Planner API

[![tests](https://github.com/osamaayub/fuel-route-planner/actions/workflows/tests.yml/badge.svg)](https://github.com/osamaayub/fuel-route-planner/actions/workflows/tests.yml)
![Django 6.1](https://img.shields.io/badge/Django-6.1-092E20)
![DRF](https://img.shields.io/badge/DRF-3.16-a30000)
![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB)

Send a **start** and a **finish** anywhere in the USA. The API returns:

| | |
|---|---|
| 🗺️ **Route** | The driving route as GeoJSON, plus a `map_url` that opens it on an interactive map |
| ⛽ **Fuel stops** | The most cost-effective places to fuel up. The range is 500 miles, so long trips get several stops. |
| 💵 **Cost** | Gallons and price at every stop, plus the **total money spent on fuel** at 10 mpg |
| ⚡ **Speed** | **One** routing API call per new trip; everything else is computed locally in milliseconds |

```bash
curl "http://127.0.0.1:8000/api/route/?start=Chicago,%20IL&finish=Los%20Angeles,%20CA"
```

---

## Live demo

| | |
|---|---|
| 🎬 **Postman live-testing video** (2 min) | [docs/demo/postman-live-testing.mp4](https://github.com/osamaayub/fuel-route-planner/blob/main/docs/demo/postman-live-testing.mp4): the dedicated Postman collection run against the API live in a GitHub Codespace, with the real OSRM router and the provided fuel price file |
| 📮 **Postman collection** | [postman_collection.json](https://github.com/osamaayub/fuel-route-planner/blob/main/postman_collection.json): 11 requests in 5 folders, each with tests. Import it and run it against `{{baseUrl}}` (default `http://127.0.0.1:8000`) |
| 📊 **Recorded live responses** | [docs/demo/](https://github.com/osamaayub/fuel-route-planner/tree/main/docs/demo): full JSON responses from the live runs (Chicago→LA, NY→Miami, Seattle→Boston, Dallas→Houston) and [summary.json](https://github.com/osamaayub/fuel-route-planner/blob/main/docs/demo/summary.json) with timings and API-call counts |
| ✅ **Test run** | [GitHub Actions](https://github.com/osamaayub/fuel-route-planner/actions/workflows/tests.yml): 54 automated tests on every push |

Run it yourself in about a minute (see [Quick start](#quick-start)), then open `http://127.0.0.1:8000/api/docs/` or the map at `/api/route/map/?start=Seattle,%20WA&finish=Boston,%20MA`.

---

## Table of contents

0. [Live demo](#live-demo)
1. [Requirements checklist](#requirements-checklist)
2. [Quick start](#quick-start) (local · Docker)
3. [API reference](#api-reference)
4. [Live results](#live-results)
5. [Architecture](#architecture)
5. [Algorithms](#algorithms)
6. [External API budget](#external-api-budget)
7. [Performance](#performance)
8. [Testing](#testing)
9. [Configuration](#configuration)
10. [Design decisions and trade-offs](#design-decisions-and-trade-offs)
11. [Project layout](#project-layout)

---

## Requirements checklist

| Requirement | How it is met |
|---|---|
| Start and finish locations within the USA | `start` and `finish` accept "City, ST", "City, State", "lat,lon" or a street address. Points outside the USA are rejected with a `400`. |
| Return a map of the route | `map` (a GeoJSON FeatureCollection) and `map_url` (an HTML page using Leaflet and OpenStreetMap) |
| Optimal, cost-effective fuel stops | A greedy algorithm that is provably optimal for this problem. A test checks it against an exact solver on 60 random routes. |
| 500-mile maximum range, several stops | No two consecutive stops are more than 500 miles apart. Long trips return several stops. |
| Total fuel cost at 10 mpg | `summary.total_fuel_cost`, plus gallons and cost per stop |
| Use the provided fuel price file | `python manage.py load_fuel_stations` imports it, merges duplicate stops and adds coordinates |
| Free map and routing API | [OSRM](https://project-osrm.org/) for routing (free, no key); OpenStreetMap tiles for the map |
| Latest stable Django | Django **6.1.4** with Django REST Framework |
| Fast responses | Stations are kept in memory and searched with a KD-tree. A repeated trip returns in about 5 ms end to end (0.4 ms inside the server). |
| 1 routing call ideal, 2–3 acceptable | **Exactly 1** per new trip, and **0** for a repeat trip or its map page. Every response reports the count in `meta.route_api_calls`. |

---

## Quick start

### Local

```bash
git clone https://github.com/osamaayub/fuel-route-planner.git
cd fuel-route-planner
python -m venv .venv && source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# the provided price file is already in data/fuel-prices-for-be-assessment.csv
python manage.py migrate
python manage.py load_fuel_stations                       # the first run also downloads the US city index (~1.7 MB)
python manage.py runserver
```

Then you can:

- 📘 explore the interactive API docs at **http://127.0.0.1:8000/api/docs/** (Swagger UI)
- 📮 import **`postman_collection.json`** into Postman
- 🗺️ open the `map_url` from any response in a browser

### Docker

```bash
docker build -t fuel-route-planner .
docker run -p 8000:8000 fuel-route-planner
```

The image imports the stations at build time and serves the app with gunicorn.

---

## API reference

| Method | Path | Description |
|---|---|---|
| `GET` / `POST` | `/api/route/` | Plan a trip. Returns JSON with a GeoJSON map. |
| `GET` | `/api/route/map/` | The same plan on an interactive Leaflet map (HTML), reusing the cached route |
| `GET` | `/api/health/` | Service status and the number of stations loaded |
| `GET` | `/api/docs/` | Swagger UI |
| `GET` | `/api/schema/` | OpenAPI 3 schema |

### Request

Send the parameters as a query string (`GET`) or as a JSON body (`POST`).

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| `start` | string | ✅ | | `"Chicago, IL"`, `"Chicago, Illinois"`, `"41.8781,-87.6298"` or a street address |
| `finish` | string | ✅ | | Same formats as `start` |
| `start_fuel_miles` | number 0–500 | | `0` | Fuel already in the tank, in miles of range |
| `corridor_miles` | number 1–50 | | `10` | How far from the route a station may be |

```bash
curl -X POST http://127.0.0.1:8000/api/route/ \
  -H "Content-Type: application/json" \
  -d '{"start": "New York, NY", "finish": "Miami, FL"}'
```

### Response

Below is a real response from the live run (the full file is `docs/demo/new_york_to_miami.json`), with the route geometry shortened.

```jsonc
{
  "start":  {"query": "New York, NY", "label": "New York, NY", "lat": 40.74838, "lon": -73.996705, "resolved_by": "city_index"},
  "finish": {"query": "Miami, FL", "label": "Miami, FL", "lat": 25.779, "lon": -80.1982, "resolved_by": "city_index"},
  "summary": {
    "distance_miles": 1280.3,          // road distance from OSRM
    "duration_hours": 24.14,
    "fuel_stops": 4,
    "total_gallons": 128.03,            // = distance / 10 mpg
    "total_fuel_cost": 378.31,          // USD, the answer to "total money spent on fuel"
    "average_price_per_gallon": 2.955
  },
  "fuel_stops": [
    {
      "stop_number": 1, "opis_id": 62790,
      "name": "7-ELEVEN #40084", "address": "US-46/US-1/US-9", "city": "Palisades Park", "state": "NJ",
      "location": {"lat": 40.846238, "lon": -73.995436},
      "route_mile": 4.2,              // where on the route the stop is
      "off_route_miles": 5.4,          // detour from the route
      "price_per_gallon": 3.099,
      "fuel_on_arrival_miles": 0.0,    // range left in the tank on arrival
      "gallons": 29.64,                 // amount to buy here
      "cost": 91.85
    }
    // … 3 more stops
  ],
  "assumptions": {"tank_range_miles": 500, "mpg": 10, "start_fuel_miles": 0.0, "corridor_miles": 10, "min_saving_per_gallon": 0.05, "min_purchase_gallons": 10, "stations_considered": 321},
  "map": {"type": "FeatureCollection", "features": ["route LineString", "start Point", "finish Point", "fuel_stop Points"]},
  "map_url": "http://127.0.0.1:8000/api/route/map/?start=New+York%2C+NY&finish=Miami%2C+FL",
  "meta": {"route_api_calls": 1, "geocoding_api_calls": 0, "route_cached": false, "elapsed_ms": 140.9}
}
```

### Errors

All errors use the same JSON shape: `{"error": "human-readable message"}`.

| Status | Cause |
|---|---|
| `400` | A required field is missing, a value is out of range, or a location is not found or is outside the USA |
| `422` | No feasible plan, for example a stretch longer than 500 miles with no station in the corridor |
| `502` | The routing or geocoding provider failed |

## Live results

These are from a real run against the public OSRM router and the provided price file (8,151 rows → 6,614 US stations), produced by `python scripts/live_demo.py`. The full responses are in [`docs/demo/`](docs/demo/).

| Trip | Miles | Stops | Fuel cost | Longest leg (mi) | Routing calls, first → repeat | Response ms, first → repeat |
|---|---|---|---|---|---|---|
| Chicago, IL → Los Angeles, CA | 2,024.4 | 9 | $614.75 | 381.4 | 1 → 0 | 1,335 → 6 |
| New York, NY → Miami, FL | 1,280.3 | 4 | $378.31 | 490.7 | 1 → 0 | 147 → 6 |
| Seattle, WA → Boston, MA | 3,038.2 | 12 | $968.58 | 490.5 | 1 → 0 | 313 → 6 |
| Dallas, TX → Houston, TX | 269.7 | 2 | $74.60 | 238.4 | 1 → 0 | 117 → 5 |

---

## Architecture

The code is split into layers with a strict direction of dependency. The HTTP layer only parses input and shapes output. The services hold the logic and have no HTTP or framework code in them. All network I/O sits in one small package.

```mermaid
flowchart TB
    subgraph API["API layer: routing/api"]
        V["views.py<br/>RoutePlanView · RouteMapView · HealthView"]
        S["serializers.py<br/>request validation + OpenAPI schema"]
        E["exceptions.py<br/>domain errors → 400 / 422 / 502"]
    end

    subgraph SVC["Service layer: routing/services"]
        P["planner.py<br/>orchestration + cache"]
        L["locations.py<br/>input → coordinate"]
        ST["stations.py<br/>corridor search (KD-tree)"]
        O["optimizer.py<br/>minimum-cost fuel plan"]
        G["geo.py<br/>haversine · city index"]
    end

    subgraph CL["Clients: routing/clients (the only network I/O)"]
        OS["osrm.py"]
        NO["nominatim.py"]
    end

    D["domain.py<br/>dataclasses shared by every layer"]
    DB[("SQLite<br/>FuelStation")]
    C[("Django cache<br/>routes, 24 h")]

    V --> S
    V --> P
    V -.errors.-> E
    P --> L --> G
    L -.street address only.-> NO
    P --> C
    P -.cache miss.-> OS
    P --> ST --> DB
    P --> O
    SVC --- D
    CL --- D
```

| Layer | Responsibility | Depends on |
|---|---|---|
| `routing/api` | HTTP: validates input with DRF serializers, generates the OpenAPI docs, maps errors to status codes, renders the map page | services |
| `routing/services` | Business logic: resolves locations, searches the corridor, optimises fuel, assembles the response | domain, clients, models |
| `routing/clients` | Talks to OSRM and Nominatim through one shared HTTP session with timeouts and a User-Agent | domain |
| `routing/domain.py` | Plain dataclasses (`Location`, `RouteResult`, `RouteStation`, `FuelStop`, `FuelPlan`) | nothing |
| `routing/models.py` | The `FuelStation` table | Django ORM |
| `management/commands` | One-off import of the price file, adding coordinates | services.geo |

### Request lifecycle

```mermaid
sequenceDiagram
    autonumber
    participant U as Client (Postman)
    participant V as RoutePlanView
    participant P as planner
    participant C as Cache
    participant R as OSRM
    participant K as KD-tree (in memory)
    participant O as optimizer

    U->>V: GET /api/route/?start=Chicago, IL&finish=Los Angeles, CA
    V->>V: validate (serializer)
    V->>P: build_trip()
    P->>P: resolve "City, ST" offline (city index)
    P->>C: get(route key)
    alt cache miss
        P->>R: 1 HTTP request (full geometry)
        R-->>P: polyline, distance, duration
        P->>C: set(route, 24 h)
    end
    P->>K: stations within corridor + their mile markers
    K-->>P: candidate stations (ms)
    P->>O: plan_fuel_stops()
    O-->>P: stops, gallons, cost
    P-->>V: trip dict (+ GeoJSON)
    V-->>U: 200 JSON (+ map_url)
```

---

## Algorithms

### 1. Coordinates for every station (at import time)

The price file has an address, city and state, but no coordinates. `load_fuel_stations`:

1. normalises city names (`St.` → `saint`, `Ft` → `fort`, punctuation) and state names or codes;
2. looks each stop up in an open US city index of about 30,000 places, so every stop is placed at its city's coordinates;
3. merges duplicate truck-stop IDs, keeping the lowest price;
4. bulk-inserts the stops into the database and prints how many were loaded, unmatched or invalid.

Because this happens once, **no geocoding happens while a request is being served**.

### 2. Stations along the route (`services/stations.py`)

1. **Densify** the route so consecutive points are at most 1 mile apart. This means a station next to a long straight stretch of road is still detected.
2. Turn every point into a **3D unit vector**, so straight-line distances between vectors match real distances on the globe, and build a `scipy` **cKDTree**.
3. **Prefilter** stations to the route's bounding box, then query all of them in **one vectorised call** with `distance_upper_bound = corridor`.
4. Each match gets a distance from the route and a **mile marker** (the cumulative distance at its nearest route point). Mile markers are scaled to OSRM's road distance.

Complexity: building the tree takes O(n log n) for n route points, and each of the m stations is a single O(log n) query.

### 3. Minimum-cost fuelling (`services/optimizer.py`)

This is the classic *gas station problem*. Stations are ordered by mile marker and the tank holds one range R (500 miles). At each stop:

```
if a cheaper station lies within R:
    buy just enough fuel to reach the first such station
elif the destination is within R:
    buy just enough fuel to finish
else:
    fill the tank, then drive to the cheapest station within R
```

**Fewer pointless stops.** `MIN_SAVING_PER_GALLON` (default **$0.05**) means a station only counts as "cheaper" if it saves at least 5¢ a gallon. Without it, the strictly optimal plan may stop for a 1¢ saving. With it, trips need far fewer stops for a cost difference of cents. In the same spirit, `MIN_PURCHASE_GALLONS` (default **10**) skips an optional top-up of fewer than 10 gallons when the tank already reaches the next stop. Set both to `0` for the strict mathematical optimum.

**Why it's optimal:** fuel bought here is only worth carrying past a cheaper station if that station can't be reached, so you never buy more than you need to reach a cheaper stop. When no cheaper stop is in reach, filling up here is the cheapest way to cover the distance to wherever fuel is bought next. The test `test_matches_exact_dp_on_random_routes` confirms this against an exact dynamic-programming solver on 60 random routes.

**Cost model.** The truck starts empty and fills up at a station within 25 miles of the origin. Fuel used to reach that station is billed at its price. The truck arrives at the destination empty, so **total cost = (distance ÷ 10 mpg) gallons, each bought at its stop's price**. Passing `start_fuel_miles` models a truck that already has fuel; that fuel isn't billed.

---

## External API budget

| Scenario | Routing calls | Geocoding calls |
|---|---|---|
| Inputs given as `"City, ST"` or `"lat,lon"` | **1** | 0 |
| The same trip again, or its `map_url` | **0** (cache) | 0 |
| Inputs given as free-form street addresses | 1 | 1 per address (at most 2) |

Every response reports these counts in `meta`.

---

## Performance

| Step | Cost |
|---|---|
| Resolving a location (city index) | dictionary lookup, microseconds |
| Routing (OSRM) | one network round trip, the dominant cost |
| Corridor search, coast to coast | a few milliseconds (vectorised KD-tree) |
| Optimiser | O(stations in corridor) |
| Cached trip | about 5 ms end to end, 0.4 ms inside the server (the whole plan is cached, not just the route) |

The stations are loaded into numpy arrays once per process. The city index is loaded once and kept in memory with `lru_cache`.

---

## Testing

```bash
python manage.py test routing -v 2
```

GitHub Actions runs the same suite on every push (`.github/workflows/tests.yml`).

**54 tests**, no network access needed:

| Suite | What it checks |
|---|---|
| `test_optimizer.py` | Buying exactly enough to reach a cheaper stop · several stops on long trips · starting with fuel · gaps longer than one tank (422) · no station near the origin · minimum saving and minimum purchase rules · **matching an exact DP solver on 60 random routes** |
| `test_geo.py` | City and state normalisation ("St. Louis", "Ft Worth", full state names) · offline city lookup · haversine against known distances · chord/mile conversion · unit vectors · USA bounds (lower 48, Alaska, Hawaii vs. London, Mexico City, Sydney) |
| `test_locations.py` | `lat,lon` input · "City, State" resolved offline with **no API call** · street addresses fall back to Nominatim · results outside the USA rejected · unknown and empty input |
| `test_stations.py` | Route densified to ~1-mile gaps with endpoints kept · stations sorted by route mile and inside the corridor · wider corridor finds more · mile markers scaled to road distance · route with no stations nearby |
| `test_clients.py` | OSRM URL is `lon,lat` and asks for full geometry · response parsed to miles and hours · network error, bad JSON and `NoRoute` → `ExternalServiceError` · User-Agent header sent |
| `test_api.py`: import | Duplicate stops merged to the lowest price · "St. Louis"-style names matched · unknown cities skipped |
| `test_api.py`: API | End-to-end plan · off-route and needlessly expensive stations excluded · stops at most one tank apart · **one routing call across repeat requests and the map page** · POST with JSON and coordinates |
| `test_api.py`: real OSRM | **Responses captured from `router.project-osrm.org`** (Chicago→Los Angeles, New York→Miami) replayed through the real HTTP client · `NoRoute` → 502 |
| `test_api.py`: errors, docs, map | 400 validation · 502 outage · OpenAPI schema and Swagger UI · map page sends a Referer so OpenStreetMap tiles load |
| `test_api_contract.py` | Total cost = sum of stop costs · gallons × price = cost per stop · no purchase over a 50-gallon tank · GeoJSON is `[lon, lat]` with route line and stop points · repeat request served from cache with **0 routing calls** · GET and POST give the same plan · starting full buys less fuel · every error is `{"error": "..."}` · 405 · health check |

The tests use a small sample price file (`routing/tests/sample_fuel_prices.csv`) and need no network access.

---

## Configuration

| Setting / environment variable | Default | Purpose |
|---|---|---|
| `FUEL_PLANNER["TANK_RANGE_MILES"]` | `500` | Vehicle range |
| `FUEL_PLANNER["MPG"]` | `10` | Fuel economy |
| `FUEL_PLANNER["CORRIDOR_MILES"]` | `10` | Default maximum distance of a station from the route |
| `FUEL_PLANNER["MIN_SAVING_PER_GALLON"]` | `0.05` | Minimum saving, in $/gal, that justifies an extra stop (`0` = strict optimum) |
| `FUEL_PLANNER["MIN_PURCHASE_GALLONS"]` | `10` | Skip optional top-ups below this many gallons (`0` = strict optimum) |
| `FUEL_PLANNER["ORIGIN_RADIUS_MILES"]` | `25` | Distance within which the first fill-up must be, when starting empty |
| `OSRM_BASE_URL` | `https://router.project-osrm.org` | Point this at a self-hosted OSRM instance for production |
| `NOMINATIM_URL` | public Nominatim | Geocoder used for street addresses |
| `ROUTE_CACHE_SECONDS` | `86400` | How long a route stays cached |
| `DJANGO_DEBUG`, `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS` | development values | Deployment settings |

---

## Design decisions and trade-offs

- **Coordinates added at import, not per request.** A request never waits on geocoding and spends none of the API budget on it. The trade-off is city-level precision for stations, which is why the default corridor is 10 miles. Rooftop geocoding of about 8,000 addresses would need a paid geocoder; it would only fill the `latitude` and `longitude` columns, and nothing else would change.
- **OSRM rather than a keyed API.** It is free, needs no account, and returns the full geometry plus distance and duration in a single request. For production, self-host it, which only requires changing `OSRM_BASE_URL`.
- **In-memory KD-tree rather than PostGIS.** Around 8,000 points fit comfortably in memory, and there is no extra infrastructure to run. If the station set grew to millions, PostGIS with `ST_DWithin` on a buffered route would be the next step.
- **Greedy optimiser rather than a linear-programming solver.** It is provably optimal for this problem, runs in linear time and has no dependencies.
- **Cache in local memory.** Swap in Redis through `CACHES` when running more than one worker.
- **DRF serializers plus drf-spectacular.** Validation and the API docs come from one source of truth, and Swagger UI comes for free.

---

## Project layout

```
config/
  settings.py                   Django + DRF + planner settings
  urls.py                       /api/…, /api/docs/, /api/schema/
routing/
  api/
    serializers.py              request validation, response schema
    views.py                    RoutePlanView, RouteMapView, HealthView
    exceptions.py               error → status mapping
    urls.py
  services/
    planner.py                  orchestration, caching, response assembly
    locations.py                input → coordinate (offline first)
    stations.py                 corridor search (KD-tree)
    optimizer.py                minimum-cost fuel plan
    geo.py                      haversine, unit vectors, city index
  clients/
    http.py                     shared session, ExternalServiceError
    osrm.py                     routing
    nominatim.py                geocoding fallback
  domain.py                     dataclasses
  models.py                     FuelStation
  management/commands/load_fuel_stations.py
  templates/routing/map.html    Leaflet map
  tests/                        54 tests: optimiser, geo, locations, stations, clients, API
data/                           put the price file here
Dockerfile · .github/workflows/tests.yml · postman_collection.json
```
