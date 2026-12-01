# Multi-Asset Product Analytics

A product-analytics toolkit for a Retirement & Multi-Asset Product team:
it turns a multi-asset strategy book into the product health checks,
competitive positioning, and executive reporting a Multi Asset Product
Analyst produces every quarter.

Built as the role project for the T. Rowe Price — Multi Asset Product
Analyst (Req 81079, Baltimore) application.

**All data is synthetic and seeded.** No real fund, strategy, AUM,
flow, or return data is used, and nothing here is a claim about any
real company or its products.

## What it does

- **Data validation** (`product_analytics/validation.py`) — extraction
  checks before any KPI is published: missing values, duplicate
  strategy names, unknown asset classes, non-positive AUM, negative
  volatility, out-of-range expense ratios and returns. Errors drop the
  row; warnings are kept and reported; nothing is silently dropped.
- **Product health KPIs** (`product_analytics/kpi.py`) — 1/3/5-year
  excess return vs benchmark, net-flow rate as a share of AUM, a
  risk-adjusted (Sharpe-like) return, and a composite 0–100 health
  score with Strong / Watch / At Risk bands, plus a suite rollup
  (total AUM, total flows, mean excess return).
- **Competitive positioning** (`product_analytics/positioning.py`) —
  Morningstar / eVestment-style peer comparison: each strategy's
  3-year return is ranked against its asset-class peer universe and
  placed in a quartile (1 = top quartile), with peer median and
  percentile.
- **Automated reporting** (`product_analytics/reporting.py`) — an
  executive KPI scorecard as CSV (opens in Excel) with a plain-language
  recommendation per strategy, and a self-contained HTML dashboard
  that tells the visual story for leadership and governance forums.

## Layout

```
multi_asset_product_analytics/
  product_analytics/
    data.py         seeded strategies + peer universes
    kpi.py          health KPIs and composite score
    positioning.py  peer percentile / quartile ranking
    validation.py   extraction + validation checks
    reporting.py    scorecard CSV + dashboard HTML
  tests/
    test_product_analytics.py   12 pytest tests
  run_product_analytics.py      end-to-end pipeline (CLI)
  product_analytics_report.json seeded-run summary
```

## Run it

```bash
python3 -m pytest tests/ -q
python3 run_product_analytics.py output
```

## Measured results (seeded run, `product_analytics_report.json`)

- 12 strategies across Equity, Fixed Income, and Multi-Asset
- Total AUM $61,700m; total net flows +$2,431m over 12 months
- Mean 3-year excess return +0.33pp vs benchmark
- 0 validation issues on the seeded data
- Top strategy by health score: US Large Cap Core Equity (69.4)
- 3 strategies flagged At Risk, each with a plain-language next step

## Honest limits

- The peer universes are small seeded lists (10 peers per asset
  class), not a real Morningstar or eVestment peer group.
- Dashboards are built with Python and HTML here, not Power BI or
  Tableau — those tools are named in the job posting and are a gap
  in the author's verified skills, not claimed here. The scorecard
  CSV opens in Excel, and the KPI logic is tool-agnostic.
- Snowflake and Alteryx are also named in the posting and are gaps;
  the pipeline here uses SQLite-free in-memory data and plain CSV
  output, with the same extraction → validation → analysis →
  reporting shape.
