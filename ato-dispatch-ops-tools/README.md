# ATO Dispatch & Operations Tools

A full-stack demo of the dispatch, yard and asset tools an Aurora Trucking
Operations (ATO) team uses to run a commercial driverless trucking fleet:
a TypeScript + React dispatch board, a Node REST API, and a PostgreSQL
schema for the same data model.

Built as the role project for the Aurora **Software Engineer, Customer
Experience** and **Senior Software Engineer, Customer Experience** roles
(Ashby, Dallas TX, posted Dec 3, 2026): the ATO Tools team builds the
dispatch and operations tools that dispatchers, fleet technicians and
terminal teams use around the clock.

**Demo project. All trucks, terminals, loads and people are synthetic.**
Nothing here contacts a real Aurora system, and no production deployment,
customer use, or real fleet history is claimed.

## What it does

- **Dispatch board (React + TypeScript)** — fleet snapshot, create-dispatch
  form, dispatch list with launch/complete actions, truck table with a
  status filter, and an exceptions list with guided resolution.
- **REST API (Node + TypeScript, no framework)** — `GET /api/trucks`,
  `/api/dispatches`, `/api/exceptions`, `/api/assets`, `/api/yard`,
  `/api/metrics`, `/api/audit`; `POST /api/dispatches` (auto-assigns the
  free truck with the fewest miles since inspection plus a free trailer),
  `/launch`, `/complete`, `/exceptions` (delay / recovery / service_hold),
  `/exceptions/:id/resolve` (resume / deliver / cancel), `/yard/move`
  and `/yard/release`.
- **Guided exception workflow** — a service hold pauses the dispatch; a
  resolution note is required for the audit trail; resolving with
  "deliver" completes the load and frees the truck and trailer at the
  destination terminal.
- **Yard management** — park a truck in a free yard slot, release it back
  to available; occupied slots and non-available trucks are rejected.
- **PostgreSQL schema (`db/schema.sql`)** — terminals, trucks, assets,
  yard slots, dispatches, exceptions and an audit trail, with the indexes
  the dispatch board's lookups need. The TypeScript store in `src/store.ts`
  mirrors these tables in memory so the demo runs without a database
  server.

## Run it

```bash
npm install
npm run build   # tsc + esbuild React bundle
npm start       # serves the board at http://localhost:3000
npm test        # build + node:test suites (store + HTTP API)
```

## Demo flow

1. Open http://localhost:3000 — the seeded board shows 6 trucks across
   Dallas, Houston and El Paso, one in-transit dispatch and one open
   delay exception.
2. Create a dispatch Dallas → Houston; the board auto-assigns truck
   AUR-101 (fewest miles since inspection) and trailer TRL-502.
3. Launch it, report a service hold, then resolve it with "deliver" —
   the truck and trailer come free at Houston and the audit trail records
   every step.

## Tests

`npm test` runs 14 tests: store rules (auto-assignment, launch/complete
lifecycle, exception workflow, yard occupancy, audit trail) and HTTP API
tests against a live server on an ephemeral port (happy paths, 400s and
404s).

## Skills used

Only skills Dharma has verified: TypeScript and React are the JD's stack
for this team and are used here in a portfolio demo; the backend patterns
(REST APIs, SQL data modeling, automated tests, Git code review, CI-style
build/test scripts) match his verified Python/Java API and testing work.
No production TypeScript/React experience is claimed.
