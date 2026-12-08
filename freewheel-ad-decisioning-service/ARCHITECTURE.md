# Architecture — FreeWheel-Style Ad Decisioning Service

## Flow of one request

```text
AdRequest ──► targeting.is_eligible (per line item)
                  │  device / genre / geo / daypart / budget / frequency cap
                  ▼
             eligible items ──► pacing.pacing_factor ──► effective bid
                  │  fair-share scaling; 0 when the budget is gone
                  ▼
             auction.select_winner ──► highest effective bid, id tie-break
                  │
                  ▼
             service.DecisionService.decide
                  │  books cost (CPM/1000), bumps the impression count,
                  │  appends one JSONL line, returns the Decision
                  ▼
             Decision (served or unfilled:<reason>)
```

## Why it is shaped this way

- **Targeting is pure.** `is_eligible` takes the line item, the request,
  and the impression counts and returns a boolean plus a reason. No
  hidden state means every eligibility decision is unit-testable and
  every rejection is explainable — the same property a QA team needs
  from a real ad server.
- **Pacing is separate from the auction.** The auction only compares
  numbers; pacing only produces a scaling factor. Changing the pacing
  policy (e.g. intraday demand curves) touches one small module, and
  the auction test that proves pacing can flip a winner pins the
  contract between them.
- **The service owns the mutable state.** Line-item spend, per-user
  impression counts, and the decision log live in one class, so a
  decision is atomic: the winner, its booked cost, and its log line
  are written by the same call.
- **The log is the audit trail.** One JSON line per decision, with the
  request id, the winning line item, the price, and the reason. An
  unfilled request carries the first rejection reason, so fill-rate
  drops can be traced to a cause (daypart, genre, cap) instead of
  guessed at.

## Deployment sketch (Linux)

The service is stdlib-only Python, so the deployment surface is small:

- Run as a systemd unit behind a reverse proxy, one process per core,
  with the decision log on a persistent volume. State is in memory in
  this portfolio version; a production deployment would move line items
  and impression counts into a shared store (e.g. Redis) so restarts
  and horizontal scaling do not reset budgets or caps.
- Unit and integration tests (`tests/`) gate merges in CI: the suite
  pins the seeded demo numbers and the pacing-flip behaviour, so a
  change to targeting or pacing breaks a test instead of silently
  changing which ads serve.
- A Dockerfile and a health endpoint would be the next steps; neither
  is claimed here.

## What is deliberately not built

- No HTTP layer, no database, no real-time bidding exchange, no
  second-price auction, no reserve price. The JD asks for clean code,
  testing frameworks, documentation, and system-architecture analysis;
  this project demonstrates those on the decisioning core rather than
  pretending to be a production ad server.
- No Go. The posting lists Go among its skills; Go is not a verified
  skill for this candidate, so the service is Python-only and the gap
  is flagged in the application package, not papered over.
