# Capital-Project Investment Analysis

A Python toolkit for the investment analysis a Strategic Finance Analyst
does on major capital projects, joint ventures, and acquisitions: build the
discounted cash-flow model, compute NPV / IRR / payback, run the Monte
Carlo Investment Risk Analysis over the key value drivers, and rank the
drivers by one-way sensitivity — then print the one-page summary that goes
with an Authorization Request.

Built as the role project for **Marathon Petroleum — Strategic Finance
Analyst, Req 00025592 (Findlay, OH)**: financial modeling of major capital
projects, NPV and IRR, Monte Carlo analysis, Investment Risk Analysis,
scenario and sensitivity work, and presentation-ready summaries for senior
leadership.

**Update Dec 9, 2026 — Etsy Analyst, Strategic Finance (JR6187-1):** added
the operating-expense side of the same Strategic Finance job —
`investment_analysis/opex_forecast.py` plus `run_opex_forecast.py`: monthly
actuals vs budget and variance for three partner orgs (People & Workplace,
Legal, Finance), a least-squares trend forecast for the rest of the year,
3-month run rate, prior-forecast accuracy (MAPE), and the forecast-model
quality-control checks (variance beyond a 10% review threshold, MAPE above
an 8% accuracy threshold, stale forecast). Demo results (synthetic,
seeded): consolidated Jan–Sep actual $8,180k vs budget $7,875k (+$305k);
full-year forecast $11,175k vs budget $10,500k (+$675k); People &
Workplace is the driver (+$350k YTD, Jun–Sep each over 10% above budget);
Legal's May spike ($241k vs $185k budget, +30.3%) is flagged. No other
behaviour changed; all original results still hold.

**All data is synthetic and seeded in code.** No real company, project, or
market data appears anywhere, and nothing here was used in production or by
any real company. It is not a Marathon Petroleum system and claims no
affiliation.

## What it does

| Module | JD item |
|---|---|
| `investment_analysis/cashflows.py` | **Financial model** — capex schedule, operating cash flows (throughput × margin − opex − tax, with straight-line depreciation), NPV, IRR (bisection), payback and discounted payback |
| `investment_analysis/montecarlo.py` | **Investment Risk Analysis** — triangular driver distributions (capex, throughput, margin, opex, discount rate), 10,000 seeded trials, P10/P50/P90 NPV and IRR, P(NPV > 0) |
| `investment_analysis/sensitivity.py` | **Scenarios and sensitivity** — downside / base / upside cases, one-way ±10% tornado ranked by NPV swing |
| `investment_analysis/report.py` | **Authorization Request summary** — plain-text one-pager plus a year-by-year cash-flow CSV |
| `run_investment_analysis.py` | End-to-end demo: prints the summary and writes `output/` files |

## The demo project

A refinery debottleneck: $220mm capex over 2 construction years, 15-year
operating life, 24.0 kbpd added throughput at $11.50/bbl margin,
$48mm/yr fixed opex, 21% tax, 9% discount rate.

## Results (seeded, reproducible — `python run_investment_analysis.py`)

- **Base case:** NPV **$120.0mm** at 9%, IRR **17.0%**, payback **5.9 years**
  (discounted: 8.2 years).
- **Scenarios:** downside NPV −$107.1mm (IRR 1.6%); base $120.0mm (17.0%);
  upside $340.0mm (29.1%).
- **Monte Carlo, 10,000 trials:** NPV P10 $6.3mm, P50 $88.9mm, P90
  $176.6mm; IRR P10 9.5%, P50 14.8%, P90 20.0%; **P(NPV > 0) 91.7%**.
- **Sensitivity (±10% per driver):** margin and throughput tie for the
  biggest NPV swing ($117.7mm each); opex $56.1mm; discount rate $39.0mm;
  capex $37.6mm. The return rests on the margin and throughput assumptions,
  not on the capex estimate.

## How it differs from the other projects in this repo

- `monte-carlo-xva-benchmark` runs Monte Carlo on derivatives exposure
  (CVA/FVA/KVA) for model validation; this runs Monte Carlo on capital
  project returns (NPV/IRR) for an investment decision.
- `structured-finance-cashflow-model` models an ABS cash-flow waterfall
  with triggers and performance tests; this models a single capital
  project's DCF with NPV/IRR, scenarios, and a tornado — no tranches.
- `card-issuing-deal-pricing-model` prices commercial deals from customer
  economics; this prices a capital investment from project cash flows.

## Run it

```bash
python run_investment_analysis.py            # 10,000 trials, seeded
python run_investment_analysis.py --trials 2000 --seed 42
python -m pytest tests/ -q                  # 23 tests
```

Standard library only. No network, no real data.

**Update Dec 14, 2026 — Biogen Data Analyst, Decision Intelligence
(744000045179669):** added `investment_analysis/clinical_portfolio.py` —
staged clinical-program Monte Carlo eNPV (phase costs, success
probabilities, launch timing, peak sales), scenario percentiles, and a
budget-constrained portfolio optimizer ranking programs by eNPV per
remaining cost. Synthetic seeded data only; no Biogen data or affiliation.
46 tests pass.

**Update Dec 15, 2026 — MetLife MIM Analyst, Alternatives/Private Equity (21745):** added `investment_analysis/private_equity.py` — synthetic fund monitoring: commitments, paid-in, unfunded, DPI/TVPI/RVPI, fund IRR, NAV by strategy, below-cost watchlist, and commitment pacing gap to a target NAV. Sample book: $200mm committed, $160mm paid in, TVPI 1.13x. All data synthetic; no real fund or MetLife data.

**Update Dec 15, 2026 — Stripe Finance & Strategy Analyst, Crypto (8477964):**
added `investment_analysis/crypto_revenue_forecast.py`: driver-based stablecoin
revenue forecast (volume x take rate x active share), downside/base/upside
scenarios ($38.0mm / $45.1mm / $56.9mm synthetic annual), variance vs actuals,
and one-way sensitivity (take rate is the biggest driver). 6 new tests; full
suite 58 passed. Synthetic data only.
