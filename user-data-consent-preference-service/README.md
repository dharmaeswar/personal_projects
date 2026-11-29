# User Data Consent Preference Service

A portfolio project for Netflix's **Full-stack Engineer 4, User Data &
Consent Experiences** role (JR43707): the backend service behind a
privacy-consent experience — versioned per-user consent records plus a
server-driven UI layer that lets the client render whatever the server
describes, with no consent logic in the client.

**All data is synthetic and seeded in code.** No real person, member, or
company data is used, and nothing here describes a real Netflix system.

## Problem statement

A streaming product must collect first-party data and privacy consent
across web, TV, and mobile, under different rules per region (GDPR
opt-in, CCPA opt-out), while keeping the experience consistent and
shippable without a client release. The service therefore owns two
things: the consent record itself, and the JSON description of the
consent screens the client renders.

## What it does

- **Consent store** (`consent/store.py`) — per-user records with region
  defaults (EU starts opted out of every non-essential purpose; US-CA
  starts opted in except data sharing), partial updates with optimistic
  concurrency (a stale `expected_version` returns a conflict and
  changes nothing), a full change history per user, and erasure that
  turns every purpose off while keeping an audit tombstone. The
  `essential` purpose can never be switched off.
- **Server-driven UI** (`consent/experience.py`) — builds the consent
  experience JSON for a region and surface: an intro screen, one or
  more choice screens (TV shows at most 2 toggles per screen, web up
  to 5), and a confirmation screen. A validator checks every
  definition: each non-essential purpose appears exactly once as a
  toggle, essential is never a toggle, every toggle has a label, and
  button actions are known.
- **HTTP API** (`consent/api.py`, standard library only) — `POST
  /consent`, `GET /consent/{user_id}`, `POST /consent/{user_id}`,
  `DELETE /consent/{user_id}`, `GET
  /ui/consent-experience?region=EU&surface=web`, `GET /health`. Errors
  are JSON: 400 bad request, 404 not found, 409 version conflict.
- **Demo** (`run_demo.py`) — create an EU record, render the web
  experience, update two purposes, show a stale-version conflict
  being rejected, then erase.

## How to run

```bash
pip install -r requirements.txt   # pytest only
python run_demo.py                # demo: create, render, update, conflict, erase
python -m pytest -q               # tests
python -m consent.api             # serve the API on http://127.0.0.1:8080
```

Requires Python 3.12. The app code uses only the standard library, so
it runs anywhere with system Python.

## Demo results (real run)

```text
Created (EU defaults, all non-essential off):
{
  "essential": true,
  "analytics": false,
  "personalization": false,
  "marketing": false,
  "data_sharing": false,
  "ads": false
}

Experience consent-eu-web: 3 screens, validation problems: none
  consent-intro: ['text', 'button', 'button']
  consent-choices-1: ['toggle', 'toggle', 'toggle', 'toggle', 'toggle', 'button']
  consent-done: ['text', 'button']

Updated to version 2: analytics=True, personalization=True
Stale update rejected as expected: version conflict: expected 1, current is 2

Erased: version 3, all purposes off: True, history entries: 3
```

## Test results (real run)

```text
python -m pytest -q
27 passed
```

Store 12, experience 7, live HTTP API end to end 8.

## Honest limits

- The store is in-memory: it stands in for a persistent datastore, it
  is not one. Records do not survive a restart.
- The API is plain Python `http.server`, not a production Java/Spring
  Boot or TypeScript/React service, and there is no GraphQL layer —
  the server-driven UI is served as plain JSON over REST.
- The web client is the JSON experience itself; there is no React
  front end in this project.
- No real privacy regulation logic is encoded beyond the region
  defaults; GDPR/CCPA handling here is a simplified model, not legal
  advice.
