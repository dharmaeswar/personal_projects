# Tax-Aware Direct-Indexing SMA

A separately managed account (SMA) engine that holds the individual stocks
of a benchmark index directly instead of holding an index fund, and
harvests tax losses lot by lot while staying close to the benchmark. Built
as the role project for the BlackRock — Associate, Quantitative Investment
Associate, SMA Solutions (Req R267313, Sausalito / San Francisco)
application, and extended Dec 22, 2026 with investment-oversight
analytics for the Associate, Investment Oversight and Research – SMA
Solutions role (Req R267510): tracking error, Brinson attribution,
exposure drift, anomaly flags and cross-account dispersion in
`sma/oversight.py`. The team's work is scaling
automated, quantitative SMA processes — direct indexing, fixed income,
active equity and multi-asset — with backtesting, sample testing and
statistical analysis.

**All market data is synthetic and seeded in code.** No real security,
price, index, client or BlackRock data appears anywhere, and nothing here
was used in production or by any real company. Tickers AAA–GAJ are
invented.

## What it does

- **Universe** (`sma/universe.py`) — 41 synthetic stocks across six
  sectors with benchmark weights summing to 1.0, and a seeded
  geometric-Brownian-motion price path per name over 252 trading days.
- **Tax lots** (`sma/tax_lots.py`) — FIFO tax-lot accounting with a cash
  balance: every buy creates a lot with a cost basis and buy day; sales
  realise gains or losses. A loss is disallowed under the wash-sale rule
  when the same ticker was bought within 30 days before the sale, and the
  disallowed amount rolls into the replacement lot's basis.
- **Harvester** (`sma/harvester.py`) — monthly scan for lots down at
  least 7% from cost basis with at least $1,000 of loss; sells the losing
  lot and buys the highest-return-correlated same-sector substitute with
  the sale proceeds, so benchmark exposure is kept. Wash-sale-blocked
  lots are skipped.
- **Rebalancer** (`sma/harvester.py`) — swaps substitute holdings back to
  the benchmark name once the 30-day window clears, then trades any
  benchmark name whose weight drifted more than 1% back to target,
  selling before buying so proceeds fund the buys.
- **Backtest** (`sma/backtest.py`) — one year on $1,000,000, monthly
  harvest scan plus rebalance; reports tracking error, harvested losses,
  tax alpha at a stated 24% marginal tax rate, turnover, and pre-tax /
  after-tax returns.
- **Oversight** (`sma/oversight.py`) — annualised tracking error,
  compounded active return, Brinson-Fachler allocation/selection/
  interaction attribution by segment, active-weight exposure drift,
  z-score anomaly flags on daily active returns, cross-account
  dispersion, and a bundled month-end `oversight_report`.
- **Reports** (`sma/report.py`) — writes `backtest_summary.json`,
  `harvests.csv` and `rebalance_trades.csv` into `reports/`.

## Measured result (seed 42, `python run_demo.py`)

| Metric | Value |
|---|---|
| Final value on $1,000,000 | $1,031,228.55 |
| Pre-tax return | 3.12% |
| After-tax return (24% tax rate) | 4.83% |
| Tax alpha | 1.71% |
| Tracking error (annualised) | 0.64% |
| Realised losses harvested | $71,100.41 |
| Harvests / rebalance trades | 30 / 29 |
| One-way turnover | 88.6% of capital |

## Assumptions, stated plainly

- The 24% tax rate is a single blended assumption for illustration, not a
  claim about any real client's rate; short-term vs long-term treatment
  is not modelled.
- The wash-sale rule is simplified to a 30-day buy window around the
  sale; substantially-identical-security judgement is not modelled.
- Prices are seeded synthetic paths, not market data; results show the
  engine works end to end, not what any real SMA would earn.

## Run it

```bash
python -m pytest tests/ -q   # 22 tests
python run_demo.py            # backtest + reports/ output
```

Python standard library only; pytest is the only test dependency.
