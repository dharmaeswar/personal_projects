# Member Digital Experience Service

A Node.js / TypeScript microservice for member digital experiences: member
profiles, appointment booking, and prescription refills. It is the kind of
service that powers a health-plan member portal — the same shape as the
digital experiences CVS Health builds for its members.

## What it does

- **REST API (Express):** create and fetch members, search members by name
  or care program, book and cancel appointments, request prescription
  refills. Routes are thin: validate the payload, call the service, return
  JSON. A shared error handler maps validation problems to 400s and
  unexpected failures to 500s; every request carries an `X-Request-Id`.
- **Event-driven core:** a Pub/Sub-shaped event bus. Services publish typed
  events (`member.created`, appointment and refill events) to a topic;
  subscribers handle them (reminders, refills, audit). A failing handler is
  retried with backoff (100/200/400 ms, 3 attempts) and then parked in a
  dead-letter queue, visible at `GET /ops/dead-letter`.
- **Data layer shaped like the production stores:** a PostgreSQL-shaped
  member repository (relational rows, unique member number, LIKE-style name
  search), a Redis-shaped cache with TTL and hit/miss counters fronting it,
  an OpenSearch-shaped inverted index over names and care programs, and a
  MongoDB-shaped document store for prescriptions with nested refill
  history. All stores are in-memory so the service runs and tests anywhere;
  swapping in the real clients keeps the same interfaces.
- **Cloud-native config:** every setting comes from the environment with a
  local default, the way a Cloud Run service reads its settings
  (`GOOGLE_CLOUD_PROJECT`, `PUBSUB_TOPIC`, `PORT`, `CACHE_TTL_SECONDS`).
  The event bus interface mirrors a GCP Pub/Sub publisher/subscriber pair,
  so moving to `@google-cloud/pubsub` keeps the same method signatures.

No live GCP project, PostgreSQL, Redis, OpenSearch, or MongoDB deployment
is claimed or needed. All member data is synthetic.

## Run it

```bash
npm install
npm test        # 35 tests, Node's built-in test runner
npm run demo    # exercises the service layer end to end without HTTP
npm start       # serves the API on PORT (default 8080)
```

## API

| Method | Path | Description |
| ------ | ---- | ----------- |
| GET | `/health` | Service health |
| POST | `/api/members` | Create a member (201, 400 on bad payload, 409 on duplicate member number) |
| GET | `/api/members/:id` | Fetch a member (404 when missing) |
| GET | `/api/search/members?q=...` | Search members by name or care program |
| POST | `/api/appointments` | Book an appointment (409 on overlap) |
| POST | `/api/prescriptions/:id/refill` | Request a refill (409 when none remain, 422 over days supply) |
| GET | `/ops/cache` | Cache hit/miss stats |
| GET | `/ops/dead-letter` | Events parked after failed retries |

## Layout

- `src/routes.ts` — Express routes and request validation wiring
- `src/services.ts` — business rules (members, appointments, refills)
- `src/events.ts` — Pub/Sub-shaped event bus with retry + dead-letter queue
- `src/store.ts` — PostgreSQL/Redis/OpenSearch/MongoDB-shaped stores
- `src/middleware.ts` — request ids, typed HTTP errors, error handler
- `src/validation.ts` — payload validators that list every problem found
- `src/config.ts` — environment-based configuration with local defaults
- `tests/` — 35 tests covering services, events, stores, and validation

## Membership experience module (`src/membership.ts`)

Full-stack membership features shaped like a fintech member app backend:
rewards accrual by category with tier multipliers and monthly caps,
metrics-driven engagement scoring and retention-risk bands, deterministic
experiment assignment (experimentation framework shape) with retention-lift
measurement, a TTL cache for hot member state, and a benefits-summary API
shape for mobile surfaces. 11 tests in `tests/membership.test.ts`;
synthetic data only, no live deployment claimed.
