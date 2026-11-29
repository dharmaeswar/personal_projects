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

**November 2026 update — Northwestern Mutual Software Engineer II, Field Rewards:**
the app now also covers the Field Rewards portfolio — field-agent reward
accounts that earn points for completed field activities, redeem them for
rewards, and track a tier (Bronze / Silver / Gold) from lifetime points.
See "Field Rewards" below.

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
cd backend && ./run_tests.sh   # builds and runs the 72 backend tests
mvn spring-boot:run            # starts the API on http://localhost:8080
cd ../frontend && npm install && npm test   # 19 frontend tests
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
