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
