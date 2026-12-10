# PBM Drug Pricing Optimizer

A linear-programming optimizer for pharmacy benefit manager (PBM) drug
pricing — the shape of the pricing work a PBM data-science squad does for
a reseller health plan client. It chooses a per-unit price for every drug
in a formulary book so total plan cost is minimized while pharmacy floors,
tier discount minimums, and a client financial guarantee (average net
cost per claim) are all respected, then forecasts next-quarter claim
volume so the team can size the book before re-running the optimizer.

Built for the CVS Health Data Scientist — PBM Pricing Optimization and
Advanced Analytics role (R1049928). All data is synthetic and seeded;
nothing here describes a real drug, price, claim, or client guarantee.

## What it does

- **Linear-programming pricing** (`pbm_pricing/optimizer.py`) — decision
  variables are per-unit prices in cents. The objective minimizes
  access-weighted plan cost: `sum(volume * (1 - lam * access_weight) * price)`,
  so high-access-weight specialty drugs are priced near their tier cap
  (keeping pharmacies dispensing them) while high-volume generics are
  pushed toward their pharmacy floor. Constraints: a pharmacy floor per
  drug (never below acquisition cost plus fee), a tier discount floor
  (price may never exceed AWP × (1 − minimum tier discount)), and the
  client guarantee (average net cost per claim ≤ guarantee). Solved with
  `scipy.optimize.linprog` (HiGHS). The formulation is solver-agnostic:
  the same objective, bounds, and constraint matrix map directly onto a
  commercial solver such as Gurobi.
- **Synthetic drug book** (`pbm_pricing/data.py`) — 12 drugs across 4
  formulary tiers (generics, brands, specialty, specialty-plus), with
  AWP, quantity per claim, claim counts, pharmacy floors, and access
  weights. A fixed-schedule baseline (AWP × (1 − tier discount)) is the
  "plain adjudication" price the optimizer must beat.
- **SQLite claim store** (`pbm_pricing/data.py`) — the monthly claim
  rollup loads into an in-memory SQLite database; spend by tier and by
  channel (retail vs. mail) is aggregated with SQL, the reporting shape
  a production pipeline uses.
- **Client guarantee checks** (`pbm_pricing/guarantees.py`) — pass/fail
  check of the guarantee with headroom in dollars, savings vs. baseline
  in dollars and percent, and a per-drug savings table (baseline price,
  optimized price, discount vs. AWP, savings).
- **Volume forecast** (`pbm_pricing/forecast.py`) — an OLS trend fit to
  24 months of seeded monthly claim volumes, forecasting the next 3
  months with a 95% prediction interval.
- **Reporting** (`pbm_pricing/report.py`) — the full run summary as JSON
  (`pricing_summary.json`: savings, guarantee, binding constraints, per-drug
  prices) and the per-drug price table as CSV (`price_table.csv`).

## Verified results (demo run, Dec 9, 2026)

```
Drugs: 12 across 4 tiers, 27,720 claims
Baseline cost: $24,057,667.50 ($867.88 per claim)
Optimized cost: $20,986,440.00 ($757.09 per claim)
Savings vs baseline: $3,071,227.50 (12.77%)
Client guarantee $824.49/claim: MET (headroom $67.40)
Binding constraints: floor:atorvastatin, floor:lisinopril, floor:metformin,
  floor:amoxicillin, floor:humalog, floor:januvia, floor:eliquis,
  floor:entresto, tier_cap:dupixent, tier_cap:stelara, tier_cap:trulicity,
  tier_cap:humira
Volume forecast (OLS trend, R^2=0.911): next 3 months [31,483 / 31,779 / 32,074]
```

The optimizer prices all 8 tier-1/2 drugs at their pharmacy floor and all
4 specialty drugs at their tier cap — the expected corner solution for
this objective — and the guarantee is met with $67.40 of headroom per
claim. An infeasible guarantee (below the floor-implied average cost per
claim) raises a plain `ValueError` instead of returning a bad price.

## Run it

```bash
pip install -r requirements.txt   # numpy, pandas, scipy, pytest
python run_demo.py                # optimize, check guarantee, forecast, write reports
python run_demo.py --guarantee-frac 0.97   # re-run with a looser client guarantee
python -m pytest tests/ -q        # 27 tests
```

`run_tests.sh` runs the demo and the test suite in one step. Demo output
is written to `pricing_summary.json` and `price_table.csv` in the project
directory; both are regenerable by re-running the demo.

## Project structure

```
pbm-drug-pricing-optimizer/
├── pbm_pricing/
│   ├── __init__.py        # public API
│   ├── data.py            # synthetic 12-drug book, baseline prices, SQLite claim store
│   ├── optimizer.py       # LP pricing (scipy linprog / HiGHS), binding constraints
│   ├── guarantees.py      # guarantee check, savings accounting, per-drug savings
│   ├── forecast.py        # OLS claim-volume trend + 3-month forecast
│   └── report.py          # JSON summary + CSV price table writers
├── tests/                 # 26 pytest tests (data, optimizer, guarantees, forecast, report)
├── run_demo.py            # end-to-end demo
├── run_tests.sh           # demo + tests
├── requirements.txt
├── pricing_summary.json   # demo output (regenerable)
└── price_table.csv        # demo output (regenerable)
```

## License

MIT
