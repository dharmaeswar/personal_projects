# Places Search & Geocoding API Service

A small backend service modelled on the Places-APIs domain: location
search, autocomplete, geocoding, reverse geocoding and place details for
many product teams, with provider fallback, caching, and a reliability
report. Built as the role project for Uber — Senior Software Engineer,
Places-APIs (Job 304859).

All place data is synthetic seed data created for this demo. Nothing here
describes a real Uber system, real business listings, or real provider
data. The store is in-memory, not a database.

## What it does

- `places/search.py` — autocomplete (prefix match, ranked by match quality
  then popularity) and ranked full-text search (name, address, category,
  plus a proximity bonus when an origin is given).
- `places/geocoding.py` — geocode a free-text address to a place with a
  confidence score; reverse-geocode coordinates to the nearest place
  (haversine distance).
- `places/providers.py` — provider registry: Uber's own place data first
  (free), paid third-party providers only where internal coverage is
  missing, with per-call cost accounting and a daily budget guard.
- `places/cache.py` — TTL cache that cuts repeat latency and paid calls.
- `places/service.py` — `PlacesService`: one facade over the above, with
  latency/error tracking and a `reliability_report()`.
- `places/api.py` — stdlib HTTP API (`/autocomplete`, `/search`,
  `/geocode`, `/reverse-geocode`, `/places/{id}`, `/report`).

## Run

```bash
python3 run_service.py
```

Demo output: autocomplete for "uni", a park search near Union Square,
geocoding "415 Mission St, San Francisco", reverse geocoding near Times
Square, place details, and the reliability report.

## API server

```bash
python3 -c "from places.api import serve; serve(port=8000).serve_forever()"
```

```bash
curl "http://127.0.0.1:8000/autocomplete?q=uni"
curl "http://127.0.0.1:8000/search?q=park&lat=37.7880&lon=-122.4074"
curl "http://127.0.0.1:8000/geocode?address=415%20Mission%20St"
curl "http://127.0.0.1:8000/reverse-geocode?lat=40.7580&lon=-73.9855"
curl "http://127.0.0.1:8000/places/plc-007"
curl "http://127.0.0.1:8000/report"
```

## Tests

```bash
python3 -m pytest tests/ -q
```

Python standard library only — no third-party dependencies.

## Honest limits

Seeded data covers 18 synthetic places in 6 cities; provider "coverage"
and costs are illustrative constants, not real provider terms. Matching is
token overlap, not a production search index. The service is single-process
and in-memory: no persistence, auth, rate limiting, or multi-region
operation. Not production scale.
