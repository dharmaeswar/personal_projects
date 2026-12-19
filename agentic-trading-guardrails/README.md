# Agentic Trading Guardrails

An MCP-shaped trading guardrails service: the safety layer between an AI
agent and a brokerage account. Built for the **Robinhood — Software
Engineer, Agentic Trading** role (Greenhouse 8406591, req JR110008): the
team builds the MCP surface, personal agents, and guardrails that make
agentic trading safe at Robinhood scale. This project implements that
guardrail layer end to end — backend services and MCP tools that connect
agents to brokerage systems, with correctness and idempotency as defaults.

All accounts, orders, prices, and agents here are synthetic and seeded
deterministically. No real market data, orders, or accounts are used, and
nothing here is a claim about any real institution. Python standard
library only at runtime; pytest for tests.

## What it does

- **MCP-shaped tools** (`trading_guardrails/tools.py`) — five tools with
  declared contracts: `place_order`, `cancel_order`, `get_positions`,
  `get_quote`, `approve_trade`. Each declares the OAuth-style scopes it
  needs, and every call runs the same guardrail pipeline in order:
  scope → rate limit → idempotency → limits → anomaly → approval →
  execute. A call that fails a guardrail never touches the brokerage.
- **Authorization scopes** (`scopes.py`) — `trade:place`, `trade:cancel`,
  `trade:approve`, `trade:read`, `account:read`. Deny by default: a token
  missing any required scope is denied and the missing scopes are named.
- **Trade approvals** (`approvals.py`) — orders at or above a $25,000
  notional threshold, or flagged by anomaly detection, are HELD for an
  explicit approval before they can execute. Approvals expire after 50
  service steps; a decided request cannot be decided twice.
- **Limits** (`limits.py`) — per-order notional cap ($50,000), per-account
  daily notional cap ($200,000), per-symbol position cap (5,000 shares).
- **Idempotency** (`idempotency.py`) — a retried call with an already-seen
  idempotency key returns the stored result flagged as a replay; the
  order is never placed twice. Keys are scoped per account.
- **Duplicate / anomaly detection** (`anomaly.py`) — flags duplicate
  orders, bursts (5+ orders in 10 steps), size spikes (over 3x the
  account's median qty for the symbol), and limit prices more than 5%
  from the reference price. Flagged orders are held for approval.
- **Audit trail** (`audit.py`) — append-only log of every guardrail
  decision (ALLOWED, DENIED, HELD, REPLAY, EXECUTED) with actor, action,
  and reason; serializes to JSON lines.
- **Rate limiting** (`ratelimit.py`) — token-bucket limiter per agent,
  on a step counter so behaviour is deterministic.
- **Brokerage** (`orders.py`) — a tiny deterministic brokerage that fills
  orders at reference prices and books fills back into cash and
  positions, so the guardrails protect real state.

## Run it

```bash
pip install -r requirements.txt
python -m pytest tests/ -q
python run_demo.py
```

## Demo

```
1. Small buy, fully guarded:        order ORD-000001 FILLED at $232.50
2. Same idempotency key again:      replay of ORD-000001, no second fill
3. Read-only agent tries to trade:  scope denied, missing trade:place
4. Large buy, $47,091 notional:     held for approval (APR-00001)
5. Approver approves the held trade: order ORD-000002 FILLED at $428.10
6. Duplicate of the first order:    held for approval (duplicate)
7. Positions after the session:     cash $200,584.00, AAPL 130, MSFT 170
```

Metrics for the demo run: 7 calls, 2 executed, 1 denied, 2 held,
1 replay; 7 audit entries.

## Tests

47 pytest tests, all passing:

- `test_scopes.py` — deny-by-default, missing scopes named.
- `test_orders.py` — fills, cash/position booking, insufficient funds
  and position, limit-price band, sequential order IDs.
- `test_approvals.py` — request/approve/reject, double-decide rejected,
  expiry after the TTL, per-account pending list.
- `test_limits.py` — per-order, daily, and position caps; daily
  notional accumulates per account.
- `test_anomaly.py` — duplicate, price drift, size spike, first big
  order with no history, burst, old orders not counted as a burst.
- `test_audit_idempotency_ratelimit.py` — audit filtering and JSON
  output, idempotency store scoping, bucket capacity and refill.
- `test_service.py` — end-to-end pipeline: execute, replay, scope
  denial, hold-then-approve, duplicate hold, cap denial, rate limiting,
  tool registry, audit coverage of every decision.

## Honest limits

- The brokerage is in-memory and fills instantly at reference prices;
  there is no real market, no partial fills, and no order book.
- The step counter stands in for wall-clock time in approvals, anomaly
  windows, and rate limiting, so runs are deterministic.
- "Approver" here is a token with the `trade:approve` scope, not a real
  human workflow; in production the approval step would page a person.
- No LLM or model calls anywhere: the agents are fixed tokens and the
  orders are fixed inputs, so every run is reproducible.
```

## Design choices

- **Guardrails run before execution, in a fixed order.** Scope first
  (cheapest, no state), then rate limit, then idempotency (so a retry
  never re-runs the pipeline), then limits, then anomaly, then approval.
  Nothing that fails a check reaches the brokerage.
- **Held, not rejected.** A large or anomalous order is held for an
  explicit approval instead of being silently dropped, so a legitimate
  big trade can still go through with a human in the loop.
- **Every decision is audited.** The audit trail is the evidence that
  the guardrails actually ran — including the denials and replays.

## December 2026 update — Citi Forward Deployed AI Engineer, Mortgage, Officer

Added for the Citi Forward Deployed AI Engineer, Mortgage, Officer role
(New York, NY; published Dec 10, 2026), whose team works with Spread /
Credit & Mortgage trading desks to run experiments integrating agentic
AI into trading processes and promotes AI solutions to production on an
agentic runtime with strong risk & control guardrails, stability,
maintainability and observability. New module
`trading_guardrails/desk_experiments.py`:

- **Desk experiment registry** — each experiment (desk, agent,
  hypothesis) follows a strict lifecycle DRAFT -> RUNNING ->
  PROMOTED / REJECTED, with a KILLED kill-switch state; out-of-order
  transitions and runs on decided/killed experiments are rejected.
- **Run recording + observability** — every run logs the guardrail
  outcome (ALLOWED / HELD / DENIED), latency and notional; the summary
  reports run counts, held+denied rate, exact nearest-rank p50/p95
  latency and total notional.
- **Production promotion gate** — promotion requires at least 20 runs,
  held+denied rate at or below 25%, p95 latency at or below 2,000ms,
  and explicit risk sign-off; the gate returns every failing reason so
  a desk sees exactly what blocks promotion.

9 new tests (`tests/test_desk_experiments.py`); full suite 56 passed.
Synthetic data only; no LLM or model API is called — run outcomes are
supplied by the caller, as they would be by the guardrail audit trail.
