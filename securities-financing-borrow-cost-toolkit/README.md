# Securities Financing: Borrow-Cost & Margin Toolkit

Built for the **Two Sigma — Quantitative Analyst, Portfolio Financing team**
(Financial Resource Management group) role: the team manages prime brokerage,
clearing and executing broker relationships and optimizes financing services,
costs and access across business areas, markets and asset classes. This
project implements the core of that work end to end — securities borrow-cost
curves, cost-of-carry attribution, margin-requirement simulation and
financing optimization across counterparties and trading entities — in
standard-library Python, with seeded synthetic data and PyTest coverage.

**All positions, prices, rates and fees here are synthetic and seeded.**
No real market data, broker fee schedule or proprietary Two Sigma model is
used. Haircuts and fee levels are illustrative teaching values, not any
broker's or clearing house's schedule.

## What it does

- **Borrow-cost curves** (`financing/borrow_cost.py`) — piecewise-linear fee
  in bps/year as a function of utilization (lent / lendable supply), with a
  kink at 80% utilization and a flat specialness premium for hard-to-borrow
  names; dollar cost on an ACT/360 day count.
- **Cost-of-carry attribution** (`financing/cost_of_carry.py`) — breaks a
  financed position's carry into funding, borrow fee, dividends, rebate and
  FX, in dollars and in bps/year, and aggregates across a book.
- **Margin simulation** (`financing/margin.py`) — haircut-based initial margin
  by asset class with a volatility add-on, a stressed requirement under a
  price shock at stressed vol, and margin-call shortfalls.
- **Financing optimization** (`financing/optimization.py`) — allocates borrow
  needs across counterparties cheapest-first, respecting each counterparty's
  lendable supply and each trading entity's exposure cap; reports unfilled
  borrows when supply runs short.
- **Reporting** (`financing/reporting.py`) — writes `financing_summary.json`,
  `borrow_curve.csv` and `summary.md` for the desk.

## Results on the demo book

Seeded 4-position book (2 longs, 2 shorts; 90-day holding period), $2.7M of
borrow needs across 3 counterparties:

| | Amount |
|---|---:|
| Total cost of carry (90 days) | −$61,042.19 |
| Total initial margin requirement | $2,109,500.00 |
| Optimized annual borrow cost | $55,800.00 |
| Unfilled borrows | none |

Borrow cost is optimized from $86,400 (all from the most expensive
counterparty) down to $55,800 by filling the cheapest counterparty first.

## Run it

```bash
python run_financing.py        # writes output/financing_summary.json, borrow_curve.csv, summary.md
python -m pytest tests/ -q     # 33 tests
```

## Honest scope

- Single-threaded, standard-library only; demo scale, not a production
  financing platform.
- No real borrow data: utilization, fees, haircuts and volatilities are
  seeded inputs, and the optimizer is greedy cheapest-first (exact only
  because costs are linear per counterparty — no tiered pricing or fixed
  charges are modeled).
- Securities-financing / prime-brokerage domain is new to the author; margin
  and counterparty-risk work here is adjacent to his model-validation
  background, not the same thing.
