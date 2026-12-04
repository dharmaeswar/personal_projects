# VIZIO Content Services API

A Python backend service for a SmartTV content platform, built as the role
project for the Walmart — Software Engineer III, VIZIO Content Services
application (Req R-2674054, Denver CO). It implements the team's core work:
well-scoped backend features behind a REST API, backed by a relational
database, with tests, code-review-friendly validation, and request logging.

All data is synthetic demo data. There is no Walmart or VIZIO affiliation,
no real viewer data, and no production system behind this service.

## What it does

- `GET /health` — liveness check.
- `GET /v1/titles?genre=&q=&min_year=&limit=` — search the content
  catalog: filter by genre, search titles by text, filter by release year.
  Results are ordered by popularity. Invalid filters return HTTP 400 with
  per-field errors.
- `GET /v1/titles/{id}` — one title, or HTTP 404.
- `GET /v1/titles/{id}/recommendations` — same-genre titles by popularity,
  excluding the title itself.
- `POST /v1/sessions` — start a playback session for a title on a device.
  Accepts an `Idempotency-Key` header: a retried start with the same key
  returns the original session instead of creating a duplicate.
- `POST /v1/sessions/{id}/progress` — record watch progress in seconds;
  positions past the title runtime are rejected with HTTP 400.
- `POST /v1/sessions/{id}/end` — end a session; ending twice is an error.
- `GET /v1/metrics` — per-endpoint request counts.
- Every request is logged as one JSON line (method, path, status,
  duration_ms) — the observability every service on the team carries.

The store is SQLite (`content_api/store.py`): a `titles` catalog table and
a `sessions` table with a foreign key to titles. SQLite stands in for the
MySQL/PostgreSQL relational database the team runs in production; every
query is plain parameterized SQL, so the same statements map directly
onto either engine.

## Run it

```bash
python run_service.py            # listens on 127.0.0.1:8080, seeds 12 titles
python run_service.py --port 9000 --db content.db
```

Try it:

```bash
curl localhost:8080/v1/titles?genre=drama
curl localhost:8080/v1/titles/t001/recommendations
curl -X POST localhost:8080/v1/sessions \
  -H 'Content-Type: application/json' -H 'Idempotency-Key: demo-1' \
  -d '{"title_id": "t001", "device_id": "tv-42"}'
```

## Tests

```bash
pip install -r requirements.txt
python -m pytest -q
```

37 tests pass: 24 service-layer unit tests (`tests/test_service.py`) and
13 HTTP tests (`tests/test_api.py`) that run real requests against the
server on an ephemeral port — catalog search and filters, session start /
progress / end, idempotent retries, 400/404 error paths, and metrics.

## Honest limits

- The catalog is 12 seeded synthetic titles, not a real content feed.
- The store is local SQLite, not a MySQL/PostgreSQL production database.
- The server is stdlib `http.server`, not a .NET/C# service — the JD's
  stack is .NET/C#, which is a gap in the author's record (see the resume
  notes); this project demonstrates the same backend patterns — REST
  endpoints, validation, idempotency, relational storage, tests, request
  logging — in Python, the author's verified backend language.
- Metrics and logs are in-memory / stdout, not wired to a metrics store
  or alerting system.
