# Shopper Pricing & Incentives Engine

Real-time shopper-pay pricing and incentives decision engine, built for
Instacart's Senior Software Engineer II, Pricing & Incentives
(Fulfillment) role. It models the team's actual problem: ML and backend
systems that make financially critical, compliance-sensitive decisions
about shopper pay, keeping pay fair, protecting contribution profit,
and keeping orders on time.

All data is synthetic and seeded — no real Instacart data, shoppers,
orders or pay figures.

## What it does

- **Shopper pay** (`shopper_pricing/pay.py`): per-order pay from base +
  mileage + per-item + zone boost, all in `Decimal` money (never float).
  A $7.00 minimum pay floor tops up short orders, boosts are capped at
  $12.00, and negative inputs are rejected. Every result carries a
  per-component breakdown and an audit trail.
- **Incentive targeting** (`shopper_pricing/incentives.py`): scores each
  zone by open orders / available shoppers and assigns a boost tier
  ($0 / $2 / $4 / $6) — getting shoppers online in the right place at
  the right time. An empty zone scores high but never divides by zero.
- **Tip recommendations** (`shopper_pricing/tips.py`): 5% of basket +
  $0.30/mile, clamped to $1.00–$25.00, with the inputs in the result so
  the suggestion can be explained.
- **Contribution-profit budget guard** (`shopper_pricing/budget.py`):
  total incentive spend in a window is capped at 10% of that window's
  contribution profit. Requests are funded highest-score first; a
  request that would breach the cap gets a partial grant (if >= $1.00)
  or a denial with a reason. Every decision is recorded for audit.
- **Idempotent decisions** (`shopper_pricing/decisions.py`): each
  pricing decision gets a SHA-256 id from its canonical inputs. A
  retry or duplicate event replays the stored pay instead of paying
  twice; changed inputs get a fresh decision.
- **Demo** (`shopper_pricing/__main__.py`): one 6pm pricing window over
  5 seeded Buffalo zones and 12 orders: `python -m shopper_pricing`.

## Demo result (seed 42, 6pm window)

- Zones: BUF-DOWNTOWN score 8.0 → $6 boost; BUF-SOUTH 2.2, BUF-EAST
  2.667, BUF-WEST 2.5 → $4 each; BUF-NORTH 0.667 → no boost.
- Budget: cap $500.00 (10% of $5,000 contribution profit), spent
  $18.00 — all four boosts funded in full, no partials or denials.
- Orders: 12 priced, pay $7.52–$19.00, every order at or above the
  $7.00 floor; tips $1.57–$7.04.

## Yield Management extension (Ford Senior Data Scientist, Yield Management)

The same pricing-and-incentives idea, extended to vehicle yield
management: nameplate pricing and incentive tactics under production
caps (`shopper_pricing/yield_mgmt.py`, `run_yield_demo.py`).

- **Demand model**: linear elasticity around a base price — demand
  falls as price rises, floored at zero, with bad inputs rejected.
- **Incentive tactics**: cash rebate, APR subvention, lease cash —
  each lowers the buyer's effective price and costs the business per
  unit, so a tactic only wins when the extra volume pays for itself.
- **Optimizer**: grid search over price moves (-5% to +5%) x tactics
  picks the highest-contribution plan per nameplate; the portfolio
  optimizer then allocates a total production cap to the highest
  margin-per-unit nameplates first.
- **Demo** (`python3 run_yield_demo.py`): seeded 3-nameplate portfolio
  (F-150, Escape, Mustang Mach-E). Base case contribution
  $159,000,000.00; optimized $189,313,500.00 — a $30,313,500.00 uplift,
  all within the 24,000-unit production cap.

## Tests

32 tests, stdlib only + pytest: pay floor/cap/negative-input/Decimal
correctness, boost tiers, tip floor/cap/rate bounds, budget priority
and exhaustion, decision-id stability and replay safety, a full demo
end-to-end check, plus yield demand direction and floor, tactic
trade-offs, optimizer beating the base case, and portfolio caps.

```bash
python -m pytest tests -q   # 32 passed
python -m shopper_pricing   # demo window as JSON
python3 run_yield_demo.py   # yield-management demo
```

## Honest limits

Demo scale and synthetic data: 5 zones, 12 orders, one window. The
budget rate (10%), boost tiers and pay rates are chosen constants,
not Instacart's real pricing parameters. There is no live ML model,
no real-time stream and no production deployment — the engine shows
the backend correctness, idempotency and budget-guard design the
role asks for, in working code with tests.
