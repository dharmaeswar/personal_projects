# Performance Measurement Engine

A performance measurement engine for private-markets funds — the kind of
calculation engine a Quantitative Developer on a performance team builds:
time-weighted returns (TWR), Modified Dietz, money-weighted returns (IRR),
NAV roll-forward reconciliation, benchmark-relative returns with proxy
fills, and gross-to-net fee bridges.

Built as a portfolio project for MSCI Quantitative Developer and
Software Engineer (private-capital index calculation) applications
(performance measurement systems, GIPS-adjacent methods, private
markets). Extended for the MSCI Senior Associate Software Engineer
application (Job 2026-6080) with fund multiples, pooled and neutrally
weighted IRR, and a numerical-rules lint. Extended for the TIAA
(Nuveen) Performance Engineer, Performance Analytics application
(Req R260800381) with benchmark blending, drifted-allocation and
custodian reconciliation diagnostics. Extended for the Voya Investment
Management Quantitative Analyst & Programmer application (JR0033471)
with equity attribution and risk decomposition: Brinson-Fachler sector
attribution, factor risk decomposition, a z-scored stock-selection
model with information coefficient, and tracking error. All fund data is synthetic
and seeded; nothing here describes a real fund, real NAVs, or real
GIPS verification work.

## What it does

- **Returns** (`perf/returns.py`) — TWR as chain-linked sub-period
  returns split at every external flow; Modified Dietz with
  day-weighted flows; money-weighted return (IRR) solved by bisection
  on the NPV function. Every method is a pure, auditable function over
  conserved cash flows.
- **NAV roll-forward** (`perf/nav.py`) — period-over-period NAV
  decomposition (beginning NAV + contributions − distributions +
  income + gains = ending NAV) that reconciles exactly, with no plug or
  balancing entry.
- **Benchmark-relative returns** (`perf/benchmark.py`) — arithmetic and
  geometric excess returns, plus proxy-filled returns for periods or
  assets where no direct benchmark exists.
- **Gross/net** (`perf/fees.py`) — fee and carry leg selection with a
  fully explainable gross-to-net bridge (management fee, carry above a
  hurdle, net gain).
- **Composite returns** (`perf/composite.py`) — GIPS-adjacent composite
  arithmetic: asset-weighted composite return from beginning market
  values, equal-weighted return, and equal-weighted dispersion across
  the composite's portfolios. Computation only; it claims no GIPS
  verification work.
- **Exact-decimal solver** (`perf/decimal_solver.py`) — money and IRR
  solves in `decimal.Decimal` only (floats are rejected); canonical
  flow-order summation; a safeguarded bracketing solver that brackets
  before iterating and flags ill-conditioning and multiple roots.
- **Public-market equivalents** (`perf/pme.py`) — KS-PME, Direct Alpha
  and Long-Nickels PME over exact-decimal flows and index levels,
  plus discounted flow weights that sum to 1.
- **Decimal time-weighted measures** (`perf/decimal_measures.py`) —
  Modified Dietz and unitised/index-level chaining in exact decimal
  arithmetic, with same-day flow netting before weighting.
- **Conformance harness** (`perf/conformance.py`) — every measure
  registered with a stable name and version; each run pinned to a
  data-snapshot hash, the engine version, the measure versions and an
  input hash. `run_conformance()` runs the golden vectors from the
  methodology documents plus invariant checks (date-shift, netting,
  weight sums, monotonicity, the TVPI == DPI + RVPI identity) on
  every build.
- **Fund multiples** (`perf/multiples.py`) — DPI, RVPI and TVPI in
  exact decimal arithmetic: pure ratios of money sums, no solver, so
  the identity TVPI == DPI + RVPI holds exactly and is pinned as a
  conformance invariant.
- **Pooled and neutrally weighted IRR** (`perf/pooled.py`) — the two
  standard composite money-weighted returns as separate, separately
  versioned measures: pooled merges all flows (large funds dominate);
  neutrally weighted scales each fund's flows by inverse paid-in so
  every fund counts equally.
- **Numerical-rules lint** (`perf/numerical_rules.py`) — an AST check
  that enforces the no-float rule mechanically on every decimal
  module: float literals, `float()` calls and `math` imports are
  reported as violations, and the test suite proves the checker
  catches planted violations.
- **Batch engine** (`perf/batch.py`) — single-pass computation over
  many funds and measure definitions, with a cache keyed on
  (data snapshot, measure, measure version) so identical inputs are
  never recomputed.
- **Validation** (`perf/validation.py`) — timing conventions and
  flow-classification rules, checked against the value-neutrality
  property they depend on: a flow timed at a period boundary must not
  change the period return. Includes deliberately adversarial timing
  edge cases (same-day flows, boundary flows, zero NAV) as golden-value
  regression tests.
- **Composites** (`perf/composite.py`) — GIPS-adjacent composite
  returns: asset-weighted composite return, equal-weighted return, and
  equal-weighted dispersion across portfolios in a composite.
- **Benchmark blending and reconciliation diagnostics**
  (`perf/benchmark_blend.py`) — blended benchmark returns from sleeve
  weights and component returns, with definition checks (weights must
  sum to 1); drifted-allocation reports that flag sleeves past a
  threshold; account-value reconciliation across internal-model and
  custodian data with ok/review/break severity in basis points;
  modelled-vs-actual deviation decomposed into a benchmark-definition
  part, an allocation-drift part and a residual, with an audit-trail
  finding that names the largest contributor; and data-quality checks
  for missing or negative values, missing returns and duplicates.
- **Equity attribution and risk decomposition**
  (`perf/equity_attribution.py`) — Brinson-Fachler sector attribution
  (allocation, selection and interaction effects that sum exactly to
  excess return); factor risk decomposition from asset loadings and a
  factor covariance matrix (per-factor contributions, specific
  variance, per-asset variance contributions); a stock-selection model
  as a weighted composite of cross-sectionally z-scored factors, with
  an information coefficient against forward returns; and tracking
  error from active weights and a covariance matrix. All inputs are
  caller-supplied numbers: the module holds no Axioma/Barra or
  FactSet/Bloomberg data and no real holdings or returns.

- **Macro-strategy attribution** (`perf/macro_attribution.py`) —
  decomposes a portfolio return by market, signal and theme, with
  each dimension reconciling exactly to the portfolio return; a
  plain-language RFP-ready summary and CSV tables that open in Excel
  (`run_macro_attribution.py` writes them to `demo_out/`). Built for
  the AQR Capital Macro Strategies, Product Specialist Analyst
  application (Greenhouse 8413743): the sample work in that posting is
  attribution of portfolio components by market, signal and theme, and
  client-ready written answers to investment questions.

## Run it

```bash
pip install -r requirements.txt   # pytest only; the engine is stdlib-only
python run_demo.py                 # full demo: TWR, Dietz, IRR, NAV roll-forward, benchmark, fees
python run_macro_attribution.py    # macro attribution + RFP summary and CSV in demo_out/
python run_conformance.py        # golden vectors + invariants + a 300-fund batch demo
```

## Tests

```bash
python -m pytest tests/ -q
```

Tests are golden-value regression tests: hand-computed TWR, Modified
Dietz, IRR, NAV reconciliation, proxy-fill, and gross-to-net cases,
including adversarial timing edge cases that an implementation must
reproduce exactly. The PME and decimal-solver suites add hand-computed
golden vectors (KS-PME 1.10, Direct Alpha 0.10, Long-Nickels 1.10,
decimal IRR exactly 10% and 21%) and invariant tests for date-shift,
netting, weight sums and monotonicity. The multiples and pooled
suites add hand-computed golden values (DPI 0.8, RVPI 0.4, TVPI 1.2;
pooled IRR 18.8%, neutrally weighted IRR 15.5%), and the
numerical-rules suite checks the decimal modules are float-free and
that the lint catches planted violations. The conformance suite adds
run-pinning checks (same inputs reproduce the same snapshot and
request hashes; changed inputs change the snapshot) and batch tests
(values match direct calls, identical snapshots hit the cache, and a
300-fund x 5-definition smoke run). The benchmark-blend suite adds
hand-computed golden values (60/40 blend of 10% and 4% is 7.6%; a
1,000 break on 999,000 is 10.01 bps; a 50 bps deviation split 10/30/10
bps names allocation drift as the largest contributor) and checks for
bad benchmark definitions, drifted sleeves, reconciliation severity
and all four data-quality issue kinds. The equity-attribution suite
adds hand-computed golden values (2.5% excess = 0.8% allocation +
1.6% selection + 0.1% interaction; factor variance 0.0256, specific
0.0072, total 0.0328; stock-selection scores sqrt(3/2), -0.4*sqrt(3/2),
-0.6*sqrt(3/2); tracking-error variance 0.000425) and checks for bad
weights, mismatched inputs and undefined correlations. The
macro-attribution suite adds hand-computed golden values (portfolio
return 2.60%; Rates +2.40, FX −1.00, Equities +1.20 percentage points;
Trend +1.00, Carry +0.40, Mean reversion +1.20) and checks that every
dimension reconciles to the portfolio return, that the RFP text quotes
the computed numbers, and that bad weights, empty books and missing
fields are rejected.
