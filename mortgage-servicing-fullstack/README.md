# Mortgage Servicing Full-Stack

A full-stack mortgage loan servicing app: a Spring Boot 3 REST backend and a
React (Vite) frontend. Built as a role project for mortgage-servicing
full-stack roles — ICE Mortgage Technology (Full Stack Developer, Associate
Software Developer) and Rocket Companies Servicing Technology (Software
Engineer I, Req R-083975) — whose stacks are React + Java/Spring Boot or
.NET/C# + GraphQL microservices, PostgreSQL, REST/GraphQL APIs, AWS/EKS
deployments through CI/CD, and AI-assisted development.

**November 2026 update — Upstart Senior Software Engineer, Home Lending:**
the app now also covers the borrower side of home lending — a borrower
application funnel with lending decisioning and a closing workflow — the
application, decisioning, and closing experience the Upstart Home Lending
role builds. See "Borrower application funnel" below.

**December 2026 update — Aflac Full Stack Engineer III, Global Security (Job Id 10249):**
the app now also covers the security side — a security event feed with
acknowledgement and a triage panel — the event-driven, secure-code and
front-end work the Global Security role builds. See "Security event feed"
below.

**December 2026 update — Charles Schwab Full Stack / Angular Software Development Engineer (Req 2026-127685):** the app now also covers the advisor side of financial services — an advisor client book with review tracking — the client-experience work the Schwab Advisor Services role builds. See "Advisor client book" below.

**December 2026 update — BNY Associate, Full-Stack Engineer (Oracle req 84405):** the app now also covers the securities-servicing side of financial services — custody holdings by account, corporate actions with an election lifecycle, and settlement instructions with a pending/settled/failed state machine — the full-stack Java + JavaScript work the BNY role builds. See "Securities servicing" below.

**November 2026 update — Northwestern Mutual Software Engineer II, Field Rewards:**
the app now also covers the Field Rewards portfolio — field-agent reward
accounts that earn points for completed field activities, redeem them for
rewards, and track a tier (Bronze / Silver / Gold) from lifetime points.
See "Field Rewards" below.

**December 2026 update — UnitedHealth Group / Optum Software Engineer
(Java Fullstack) - Remote (posting 101279950880):** the app now also
covers AI-style support-ticket triage — a deterministic keyword NLP
classifier behind a Spring Boot REST API that redacts sensitive patterns
before storage. See "Support-ticket triage" below.

All data is synthetic demo data. There is no ICE affiliation, no real borrower
data, and no production system behind this service.

## What it does

- Create and list mortgage loans (principal, rate, term, start date, escrow).
- Apply monthly payments split into principal, interest, and escrow; extra
  above the scheduled split goes to principal; paying the full balance closes
  the loan.
- Amortization schedule for the remaining term; the final row is adjusted so
  the balance reaches exactly zero.
- Escrow tracking: monthly amount, balance held, next annual analysis date.
- Delinquency check: a loan with no payment within 30 days is flagged.
- Idempotent payments: replaying an idempotency key returns the original
  payment instead of charging twice.

## Borrower application funnel (November 2026 update)

The borrower side of home lending, added for the Upstart Senior Software
Engineer, Home Lending role: an application moves STARTED → SUBMITTED →
APPROVED / CONDITIONAL / DENIED, then APPROVED or CONDITIONAL → CLOSING →
FUNDED. Out-of-order transitions are rejected with HTTP 409; funding is
blocked until every closing-checklist item is complete.

- **Decisioning** (`DecisioningService`, pure and deterministic): DENY when
  credit score < 620, loan-to-value > 0.90, or debt-to-income > 0.50;
  CONDITIONAL when score < 680, LTV > 0.80, or DTI > 0.43; APPROVE
  otherwise. Every rule that fires is returned as a reason, so a denied or
  conditional application always explains itself. These are demo
  underwriting thresholds, not a real lender's policy.
- **Closing checklist:** APPRAISAL, TITLE_SEARCH, HOMEOWNERS_INSURANCE,
  FINAL_DISCLOSURE — all four must be complete before funding.
- **Funnel metrics** (`GET /api/applications/funnel`): counts per stage plus
  conversion rates between stages (submitted, decided, approved, funded), so
  drop-off is visible. The frontend `FunnelPanel` renders this table.
- **Validation:** credit score must be 300–850, amounts must be positive,
  annual income must be greater than zero (DTI divides by it).

| Method | Endpoint | Result |
|---|---|---|
| POST | `/api/applications` | 201 + application (STARTED, with computed LTV and DTI) |
| GET | `/api/applications` | list of applications |
| GET | `/api/applications/{id}` | application, or 404 |
| GET | `/api/applications/funnel` | stage counts + conversion rates |
| POST | `/api/applications/{id}/submit` | SUBMITTED, or 409 |
| POST | `/api/applications/{id}/decide` | APPROVED / CONDITIONAL / DENIED with reasons, or 409 |
| POST | `/api/applications/{id}/closing` | CLOSING, or 409 |
| POST | `/api/applications/{id}/closing/{item}` | checklist item marked done, or 409 / 400 |
| POST | `/api/applications/{id}/fund` | FUNDED, or 409 while the checklist is open |

Tests: 10 `DecisioningServiceTest` cases (approval boundaries, each rule,
multiple deny reasons, LTV/DTI math), 9 `ApplicationServiceTest` cases (full
lifecycle, blocked funding, invalid transitions, funnel math), 6
`ApplicationControllerTest` cases (full funnel through the API, deny reasons,
409/404/400 shapes, funnel endpoint), 3 `FunnelPanel.test.jsx` cases
(counts and rates, empty state, failed request).

## Field Rewards (November 2026 update)

Field-agent reward accounts for the Field Rewards portfolio, added for the
Northwestern Mutual Software Engineer II role: an account earns points for
completed field activities, redeems them for rewards, and carries a tier
derived from lifetime points — Bronze below 1,000, Silver from 1,000 to
4,999, Gold at 5,000 and above. These are demo thresholds, not a real
insurer's program. A redemption lowers the balance but never the tier, and
the ledger replays to the current balance because every entry records the
balance after it was applied.

- **Idempotent earns:** an earn replayed with the same idempotency key is a
  no-op and returns the account unchanged, so a retried request cannot
  double-credit — the same rule the loan-payment endpoint already follows.
- **Redemption guard:** redeeming more points than the balance returns HTTP
  422 and leaves the account untouched, never partially applied.
- **Summary** (`GET /api/rewards/summary`): accounts per tier plus total
  points outstanding and lifetime points, so the portfolio mix is visible.
  The frontend `RewardsPanel` renders this table.

| Method | Endpoint | Result |
|---|---|---|
| POST | `/api/rewards/accounts` | 201 + account (0 points, Bronze tier) |
| GET | `/api/rewards/accounts` | list of accounts |
| GET | `/api/rewards/summary` | accounts per tier + point totals |
| GET | `/api/rewards/accounts/{id}` | account with full ledger, or 404 |
| POST | `/api/rewards/accounts/{id}/earn` | points credited, or unchanged on key replay |
| POST | `/api/rewards/accounts/{id}/redeem` | points redeemed, or 422 above balance |

Tests: 8 `RewardServiceTest` cases (zero start, earn math, idempotency
replay, tier boundaries, redeem keeps tier, over-balance rejection, summary
totals, unknown account), 5 `RewardControllerTest` cases (earn/redeem/tier
through the API, key replay, 422/404/400 shapes, summary endpoint), 3
`RewardsPanel.test.jsx` cases (tier counts and totals, empty state, failed
request).

## Investor marketplace (November 2026 update)

A client-facing investor view over the serviced loan book, added for the
Nasdaq Specialist, Software Engineering role (Atlanta, Req R0027333): the
role builds full-stack solutions that let consultants and investors make
confident decisions on the institutional investing marketplace, using
Angular / .NET Core / SQL Server / AWS / Terraform in an agile scrum. This
app's stack is the JD's accepted alternative — Spring Boot (Java) REST
backend, React frontend, PostgreSQL schema, AWS/EKS deployment through
CI/CD — and the module covers the JD's core work: full-stack feature
delivery, SQL-backed aggregates, automated tests, and a CI pipeline that
builds and tests both sides on every push.

- **Pools** (`GET /api/investor/pools`): the live loan book sliced into
  rate-band pools — prime below 5.00%, near-prime 5.00–7.00%, high-yield
  above 7.00% — each with loan count, total remaining principal, the
  principal-weighted average rate (never a plain mean of rates),
  delinquent count, delinquency rate, and average term. Pools are computed
  from the live book on every read, so the view can never go stale.
- **Decisions** (`POST /api/investor/pools/{poolId}/decisions`): a
  consultant records HOLD, WATCH, or DIVEST on a pool with a written
  rationale, so a later reviewer can see why the call was made. Decisions
  are append-only; a replayed idempotency key returns the original decision
  instead of recording the call twice. `GET /api/investor/decisions` lists
  them newest first. The frontend `InvestorPanel` renders the pool table,
  the decision form, and the recorded decisions.
- **Validation:** unknown pool → 404; missing action, blank rationale, or
  blank consultant → 400 with per-field errors.

| Method | Endpoint | Result |
|---|---|---|
| GET | `/api/investor/pools` | three pools with aggregates, always in band order |
| GET | `/api/investor/pools/{poolId}` | one pool, or 404 |
| POST | `/api/investor/pools/{poolId}/decisions` | 201 + decision, or unchanged on key replay |
| GET | `/api/investor/decisions` | decisions, newest first |

Tests: 9 `InvestorServiceTest` cases (band grouping, 5.00/7.00 boundaries,
principal-weighted rate, delinquency rate, empty book, decision recorded,
idempotency replay, unknown pool, blank rationale/consultant), 5
`InvestorControllerTest` cases (three pools through the API, single-pool
figures, decision recorded + key replay, 404/400 shapes), 4
`InvestorPanel.test.jsx` cases (pool figures and rates, decision recorded
and listed, missing rationale/consultant blocked, failed request).

## Advisor client book (December 2026 update)

An advisor's client book for the Schwab Advisor Services Client Experience
Engineering role (Full Stack / Angular Software Development Engineer, Req
2026-127685, Southlake/Austin TX): the role builds modern web applications
and RESTful APIs for advisor and client journeys, with test automation,
CI/CD, observability, and AI-assisted development. This app's stack is the
JD's accepted alternative — Spring Boot (Java) REST backend and React
frontend — and the module covers the JD's core work: full-stack feature
delivery from design through production support, validated REST endpoints,
automated tests on both sides, and a CI pipeline that builds and tests both
sides on every push.

- **Clients** (`POST /api/advisor/clients`, `GET /api/advisor/clients`):
  an advisor adds a client to the book — advisor id, client name, email,
  risk profile (CONSERVATIVE / MODERATE / AGGRESSIVE), total assets, and
  account count. Money is `BigDecimal` at scale 2, never `double`.
- **Reviews** (`POST /api/advisor/clients/{id}/review`): the advisor records
  a completed client review. A review is due when a client has never been
  reviewed or the last review is more than 365 days old; a review dated in
  the future is rejected with HTTP 400 and never stored.
- **Book summary** (`GET /api/advisor/book/summary`): clients and total
  assets per advisor, clients by risk profile, and how many clients are due
  a review. The frontend `AdvisorBookPanel` renders this table.
- **Validation:** unknown client → 404; bad email, negative assets, or a
  missing field → 400 with per-field errors.

| Method | Endpoint | Result |
|---|---|---|
| POST | `/api/advisor/clients` | 201 + client (review due) |
| GET | `/api/advisor/clients?advisorId=` | clients, optionally one advisor's book |
| GET | `/api/advisor/clients/{id}` | one client, or 404 |
| POST | `/api/advisor/clients/{id}/review` | review recorded, or 400 for a future date |
| GET | `/api/advisor/book/summary` | clients, assets, risk mix, reviews due |

Tests: 7 `AdvisorServiceTest` cases (review due at creation, review clears
the due flag, a 400-day-old review is due again, future review rejected,
unknown client, summary counts only the advisor asked for, list filter), 6
`AdvisorControllerTest` cases (create/fetch through the API, review recorded,
400/404/validation shapes, summary endpoint), 3 `AdvisorBookPanel.test.jsx`
cases (client counts and assets, empty state, failed request).

## Securities servicing (December 2026 update)

The custody side of financial services, added for the BNY Associate,
Full-Stack Engineer role (Oracle req 84405, New York NY): custody holdings,
corporate actions, and settlement instructions — the front-end + back-end
work the posting asks for (Java, HTML, CSS, JavaScript, JSON, containerization).

- Custody holdings: create and list positions per custody account (CUSIP,
  security name, asset class, quantity, market value). A CUSIP must be
  exactly 9 characters, quantity must be positive, market value cannot be
  negative — all enforced in the model, so no layer can store a bad holding.
- Holdings summary: total market value and counts/values by asset class
  (EQUITY, FIXED_INCOME, CASH, FUND), optionally for one account.
- Corporate actions: dividends, stock splits, mergers, rights offerings
  with an election deadline that cannot be in the past. Lifecycle is
  ANNOUNCED → ELECTION_OPEN → PROCESSED, never backwards.
- Settlement instructions: move a quantity of a held security on a
  settlement date that cannot be in the past. The quantity can never exceed
  the holding's quantity. State machine is PENDING → SETTLED or FAILED,
  and both end states are terminal — a settled or failed instruction can
  never change again, and a failed one keeps its reason.
- Frontend: a Securities panel shows holdings, total market value by asset
  class, and how many settlements are still pending.

| Method | Endpoint | Result |
|---|---|---|
| POST | `/api/securities/holdings` | 201 + holding |
| GET | `/api/securities/holdings?accountId=` | holdings, optionally one account |
| GET | `/api/securities/holdings/{id}` | one holding, or 404 |
| GET | `/api/securities/holdings/summary?accountId=` | count, total value, per-class mix |
| POST | `/api/securities/corporate-actions` | 201 + action (ANNOUNCED) |
| GET | `/api/securities/corporate-actions?cusip=` | actions, optionally one CUSIP |
| POST | `/api/securities/corporate-actions/{id}/open-election` | ELECTION_OPEN, or 409 |
| POST | `/api/securities/corporate-actions/{id}/process` | PROCESSED, or 409 |
| POST | `/api/securities/settlements` | 201 + instruction (PENDING), or 400 over quantity |
| GET | `/api/securities/settlements?holdingId=` | instructions, optionally one holding |
| POST | `/api/securities/settlements/{id}/settle` | SETTLED, or 409 |
| POST | `/api/securities/settlements/{id}/fail` | FAILED with reason, or 409 |

Tests: 11 `SecuritiesServiceTest` cases (holding stored with market value,
short CUSIP rejected, zero quantity rejected, summary totals by asset class,
corporate-action lifecycle, process-before-election rejected, past deadline
rejected, settlement over holding quantity rejected, unknown holding rejected,
settled instruction is terminal, failed instruction keeps its reason), 5
`SecuritiesControllerTest` cases (create/fetch through the API, short CUSIP
400, settlement lifecycle with 409 on re-settle, oversized settlement 400,
corporate-action lifecycle), 2 `SecuritiesPanel.test.jsx` cases (holdings,
market value and pending settlements, empty state).

## Security event feed (December 2026 update)

The Global Security side of financial services, added for the Aflac Full
Stack Engineer III role (Job Id 10249, Remote US, Global Security division):
a security event feed with a triage panel — the event-driven architecture,
secure code, front-end development and API work the posting asks for
(JavaScript, React, SQL, API, GitHub, Jira, cloud infrastructure).

- Security events: login failures, access denials, policy violations,
  suspicious activity and data exports, each with a severity (LOW, MEDIUM,
  HIGH, CRITICAL) and the system that raised it. Events are append-only.
- Triage: an event is acknowledged when a reviewer has seen it, and the
  acknowledged event stays in the feed, so the audit trail is never
  rewritten. The summary counts events by severity and by type, plus how
  many are still unacknowledged.
- Event-driven shape: the feed lists newest first by a monotonic sequence,
  so two events recorded in the same instant still come back in arrival
  order — the same publish contract a Kafka topic would carry. The feed is
  in-process: it models that contract, it is not a Kafka deployment.
- Secure coding: request validation runs on every write (type and severity
  required, source and detail required and length-capped); bad input returns
  HTTP 400 with per-field errors. Logs carry only the event type and
  severity — never the detail text or the source — because either may name
  accounts or systems.
- Frontend: a Security panel shows severity counts, the unacknowledged
  total, and the newest-first event list with each event's status.

| Method | Endpoint | Result |
|---|---|---|
| POST | `/api/security/events` | 201 + event (unacknowledged) |
| GET | `/api/security/events` | events, newest first |
| GET | `/api/security/events?severity=` | events of one severity, newest first |
| GET | `/api/security/events/summary` | total, unacknowledged, counts by severity and type |
| POST | `/api/security/events/{id}/acknowledge` | event acknowledged, or 404 |

Tests: 6 `SecurityEventServiceTest` cases (recorded event starts
unacknowledged, newest-first order, severity filter, acknowledge keeps the
event in the feed, unknown id throws, summary counts by severity and type),
4 `SecurityEventControllerTest` cases (record/list/acknowledge through the
API, severity query filter, invalid body 400, unknown acknowledge 404), 3
`SecurityPanel.test.jsx` cases (severity counts and event list, empty state,
failed request).

## Money rules (secure coding)

- Money is always `BigDecimal` at scale 2 — `double` is never used for money.
- A payment must at least cover this month's interest + escrow; anything
  below that is rejected with HTTP 422 and leaves the balance untouched.
- Payments on one loan are serialized on the loan lock, so concurrent
  payments cannot corrupt the remaining balance.
- Request validation runs on every write (`jakarta.validation`); bad input
  returns HTTP 400 with per-field errors, never a stack trace.
- Logs never include borrower names, balances, or full loan ids.

## Backend API

| Method | Endpoint | Result |
|---|---|---|
| POST | `/api/loans` | 201 + loan (with computed monthly P&I payment) |
| GET | `/api/loans` | list of loans |
| GET | `/api/loans/{id}` | loan, or 404 |
| POST | `/api/loans/{id}/payments` | payment split, or 422 below minimum due |
| GET | `/api/loans/{id}/payments` | payment history |
| GET | `/api/loans/{id}/schedule` | remaining amortization schedule |
| GET | `/api/loans/{id}/escrow` | escrow monthly, balance, next analysis date |
| GET | `/api/loans/{id}/delinquency?asOf=YYYY-MM-DD` | delinquent true/false |
| GET | `/api/investor/pools` | three pools with aggregates, always in band order |
| GET | `/api/investor/pools/{poolId}` | one pool, or 404 |
| POST | `/api/investor/pools/{poolId}/decisions` | 201 + decision, or unchanged on key replay |
| GET | `/api/investor/decisions` | decisions, newest first |

Worked example: a $300,000 loan at 6.5% over 360 months costs $1,896.20/mo
P&I. The first payment of $2,146.20 ($1,896.20 + $250 escrow) splits into
$1,625.00 interest, $271.20 principal, $250.00 escrow.

## PostgreSQL schema

`backend/src/main/resources/schema.sql` is the deployment DDL: `loans` and
`payments` tables with `NUMERIC(19,2)` money columns and indexes chosen for
the queries the service runs — payment history per loan, idempotency-key
lookup, and the delinquency sweep. The demo service runs on an in-memory
store; the repository interface swaps to Spring Data JPA without touching
the service.

## Run it

```bash
cd backend && ./run_tests.sh   # builds and runs the 101 backend tests
mvn spring-boot:run            # starts the API on http://localhost:8080
cd ../frontend && npm install && npm test   # 24 frontend tests
npm run dev                    # Vite dev server on :5173, proxies /api to :8080
```

## Deployment on AWS EKS

See `deploy/README.md` for the full flow. In short: multi-stage Dockerfiles
(`deploy/docker/`) build the Spring Boot API and the React/nginx frontend;
Kubernetes manifests (`deploy/k8s/`) run two replicas of each behind
ClusterIP Services, with `GET /api/loans` as the backend health probe and
nginx proxying `/api/` to the backend Service. No live cluster was used;
manifests are YAML-validated and the Dockerfiles reuse the same build
commands the project already runs locally.

## AI-assisted workflow

See `docs/ai-assisted-workflow.md` for how AI tools were used to build this
project: structured prompts, review of every suggestion, and tests proving
each change before it was kept.

## Support-ticket triage (December 2026 update)

Added for the UnitedHealth Group / Optum Software Engineer (Java
Fullstack) role: `POST /api/support/tickets` classifies a synthetic
member/support message into BILLING, PAYMENT, ACCOUNT_ACCESS, TECHNICAL,
or OTHER with a priority (LOW/MEDIUM/HIGH/URGENT), a confidence score, and
the matched terms — the API contract an AI/ML or NLP pipeline would serve.
The classifier is deterministic keyword scoring, **not** a trained model,
and no Azure, FHIR, or other external call is made. SSN-like, card-like,
email, and phone patterns are redacted before storage, and logs carry only
category and priority, never message text. Tickets move
OPEN -> IN_PROGRESS -> RESOLVED (or CANCELLED); illegal moves return 409,
validation failures 400, unknown ids 404. `GET /api/support/tickets`
filters by status; `GET /api/support/tickets/summary` counts by category,
priority, and status. The existing React (Vite) frontend, Dockerfiles, and
Kubernetes manifests cover the full-stack and deployment side. Tests:
`SupportTicketServiceTest` (5) and `SupportTicketControllerTest` (1).

## Property listings (December 2026 update)

Added for the Rocket/Xome Builder (Software Development Engineer) role
(R-085429): `PropertyListingService` models a real-estate marketplace —
listings move LISTED -> UNDER_OFFER -> SOLD, search filters by city and
max asking price (sorted by price), offers track the best offer (never
decreasing) and flag offers below 80% of asking as low. Synthetic demo
data only; no real listings, buyers, .NET/C#, MongoDB, or Azure claim.
Tests: `PropertyListingServiceTest` (5).
