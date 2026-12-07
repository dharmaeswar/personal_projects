# FIG Credit Underwriting Toolkit

First-line commercial credit analysis for financial-institutions (FIG)
borrowers: spread financial statements, compute credit ratios, build
base-case / downside-case projections, test covenant sensitivity, flag
early-warning indicators, and recommend an internal risk rating with a
written annual-review memo.

Built for the M&T Bank Financial Institutions Credit Analyst role
(Req R92702): the work of underwriting and monitoring a portfolio of
commercial credit relationships — annual reviews, covenant monitoring,
early-warning indicators, and well-supported risk ratings.

**All borrower data is synthetic and seeded.** No real borrower, bank,
or transaction data is used, and nothing here is a claim about any real
institution.

## The problem

A FIG credit analyst starts every review from the borrower's own
financial statements, each presented differently. Before any judgement
is possible the statements must be spread into one consistent layout,
the ratios computed the same way every time, the covenants tested
against the spread numbers, and the downside case shown next to the
bank base case so the committee can see what breaks first. This
toolkit does that whole chain, end to end, and writes the memo.

## What it does

- **Statement spreading** (`spreading.py`): spreads income statement
  and balance sheet into a standard layout with computed subtotals
  (EBITDA, EBIT, net income, current/noncurrent totals) and checks the
  balance-sheet identity — assets must equal liabilities plus equity.
- **Credit ratios** (`ratios.py`): leverage (total debt / EBITDA),
  interest coverage, debt-service coverage, current ratio,
  debt-to-equity, equity ratio, EBITDA margin. A zero denominator
  returns a named gap, never a made-up zero.
- **Projections** (`projections.py`): company case, bank base case and
  downside case over a 3-year horizon, with cash available for debt
  service per year; the downside case is derived from the base case
  with explicit revenue and margin haircuts.
- **Covenant sensitivity** (`covenants.py`): tests max-leverage,
  min-interest-coverage and min-DSCR covenants, reports headroom, and
  computes the exact EBITDA decline that breaches each covenant.
- **Early-warning indicators** (`covenants.py`): covenant headroom
  below 10%, DSCR below 1.25x, and year-on-year leverage / coverage
  deterioration for the continuous credit monitoring program.
- **Risk rating** (`rating.py`): transparent 1-7 scorecard from the
  four ratio factors, with the factor scores and rationale shown so a
  reviewer can see what drove the rating; a single very weak factor
  caps the rating.
- **Credit memo** (`report.py`): writes the annual-review memo as
  plain text plus a JSON summary with the same numbers.

## Run it

```bash
pip install -r requirements.txt
PYTHONPATH=. python3 run_underwriting.py   # prints the memo, writes credit_memo.txt + credit_summary.json
PYTHONPATH=. python3 -m pytest -q          # 21 tests
```

## Results (seeded demo, synthetic FIG borrower)

- Spread balances: total assets $28,200 vs liabilities + equity
  $28,200; balance-sheet identity check 0.00.
- Ratios: leverage **1.55x**, interest coverage **5.25x**, DSCR
  **2.77x**, current ratio 1.29x, equity ratio 8.5%, EBITDA margin 30%.
- All three covenants pass (max leverage 4.0x, min coverage 3.0x,
  min DSCR 1.25x); headroom 61% / 75% / 121%.
- Covenant sensitivity: leverage breaches after a **61.3%** EBITDA
  decline; interest coverage after **42.9%**; DSCR after **47.0%**.
- Early warning flagged: leverage rose 1.20x to 1.55x year on year.
- Risk rating recommended: **2** (scorecard average 2.25 across
  4 factors: leverage 1, coverage 2, DSCR 1, equity cushion 5).
- Projections, cash available for debt service over 3 years:
  company case $38,777; bank base case $37,120; downside case
  $20,763 — the downside case cuts cash available by 44%.

## Why this project is different from the others in the repo

`sb-credit-underwriting-validator` validates a small-business
underwriting *model* from the second line (champion/challenger,
backtesting, SR 26-2 findings). This toolkit does the *first-line*
work instead: spreading a borrower's statements, projecting its cash
flows, testing its covenants, and recommending its risk rating — the
daily work of a commercial credit analyst, not a model validator.
`expected-credit-loss-validation` checks loan-loss forecasting math;
`ccar-stress-loss-validation` checks stress-loss estimates. Neither
spreads statements or tests covenants.
