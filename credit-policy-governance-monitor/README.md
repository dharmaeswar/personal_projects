# Credit Policy & Governance Monitor

A credit-policy governance toolkit for a synthetic corporate-card
portfolio, built for the Brex **Credit Policy & Governance Associate**
role. It turns the written credit policy into code and runs the monthly
governance cadence over the portfolio: risk-appetite checks, exception
monitoring, highest-balance account governance, provisioning
methodology, portfolio reporting, and bank-partner policy requests.

**All data is synthetic and seeded.** No real company, customer, or
account data is used, and nothing here is a claim about any real
institution or its portfolio.

## The problem

A credit policy only works if someone checks it. The policy sets a loss-rate
target, concentration limits, a review cadence for the biggest accounts, a
provisioning floor, and a clearance SLA for exceptions — but without a
monitor, breaches sit unnoticed, the largest accounts go unreviewed, and a
bank partner's policy question goes unanswered past its due date. This
monitor runs all of those checks in one pass and produces the governance
pack: what breached, what is overdue, and what needs an answer.

## What it does

- **Policy as code** (`credit_policy_governance/policy.py`) — the risk
  appetite statement lives in one dict (`POLICY`): portfolio loss-rate
  target 1.50%, single-industry concentration 25%, single-account share
  5%, 90-day review cadence for the top 10 accounts, provisioning floor
  1.20% of balances, 30-day exception-clearance SLA.
- **Risk appetite check** (`policy.py:check_appetite`) — realised + expected
  loss rate, concentration by industry, and largest-account share, each
  against its limit with a breach flag.
- **Exception monitoring** (`credit_policy_governance/exceptions.py`) —
  over-limit, high utilisation (≥90%), 30+ and 90+ days past due,
  weakest-rating delinquency, and stale reviews. Exceptions are ranked
  High-first and aged against the 30-day clearance SLA.
- **Highest-balance governance** (`credit_policy_governance/governance.py`)
  — the 10 largest live accounts form the review queue; each is Current
  or OVERDUE against the 90-day cadence.
- **Provisioning methodology check** (`governance.py:provisioning_check`)
  — provision = balance × PD × LGD by internal rating, tested against the
  policy floor; the coverage ratio is reported, never assumed.
- **Bank-partner policy requests** (`governance.py:partner_requests`) — a
  request log with status and due dates; overdue open requests are
  flagged for an answer today.
- **Portfolio reporting** (`credit_policy_governance/reporting.py`) — the
  governance pack as text plus Hex-dashboard-ready CSVs
  (`exceptions.csv`, `top_accounts.csv`, `appetite.csv`) that open in Excel.

## Files

- `credit_policy_governance/portfolio.py` — seeded synthetic portfolio (120 accounts, 1 charged off).
- `credit_policy_governance/policy.py` — policy as code + appetite checks.
- `credit_policy_governance/exceptions.py` — exception detection, ranking, SLA.
- `credit_policy_governance/governance.py` — top-account queue, provisioning, partner requests.
- `credit_policy_governance/reporting.py` — governance pack + CSV exports.
- `run_governance.py` — entry script; prints the pack, writes `reports/`.
- `tests/test_governance.py` — 27 pytest tests.

## Run

```bash
python3 run_governance.py
python3 -m pytest tests/ -q
```

## Example output (120-account portfolio, seed 42)

- Portfolio: 119 live accounts, balances $11,927,478, utilisation 47.7%, realised losses $120,000.
- Risk appetite: loss rate 1.50% — exactly at the 1.50% limit; largest industry (Healthcare) 24.64% vs 25% limit; largest account 4.07% vs 5% limit. No appetite breach, but no headroom either.
- Exceptions: 70 open (8 High, 62 Medium); 67 past the 30-day clearance SLA. 1 over-limit, 5 accounts 90+ days past due, 53 stale reviews.
- Highest-balance accounts: 6 of the top 10 reviews OVERDUE, including the $485,000 account (113 days since review) and the $480,000 account (210 days).
- Provisioning: $58,520 vs a $143,130 floor — coverage 0.41x, **BELOW FLOOR**. The rating-based provision does not cover the policy floor; that is a finding, not a pass.
- Bank-partner requests: 4 logged, 1 OVERDUE (BP-103, provisioning-floor evidence pack, 2 days past due).

## Tests

27 passed, covering determinism, appetite breach/no-breach cases,
every exception code, SLA ageing, the top-10 queue, provisioning above
and below the floor, partner-request ageing, and CSV exports.
