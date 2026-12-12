# Systematic Futures & FX Signal Research

Researches systematic trading signals the way a quantitative research
team would: build signals, backtest them with realistic costs, combine
them into a risk-managed portfolio, and then stress-test whether the
edge survives out-of-sample data, higher costs, and delayed execution.
The focus is futures and FX — the markets Graham Capital's systematic
strategies trade — with trend, carry, and mean-reversion signals.

**All data is synthetic and seeded.** Prices are simulated with a
geometric Brownian motion that has calm, normal, and stressed
volatility regimes; FX carry is a mean-reverting rate differential.
No real market data is used, and nothing here is a claim about any
real fund, strategy, or live return.

## Signals

- **Time-series momentum** (`signals.py`): sign of the trailing
  252-day return, scaled by its own history — the classic trend
  signal for futures and FX.
- **Moving-average crossover**: 50-day above 200-day average is long,
  otherwise short.
- **FX carry**: long the higher-yielding currency of the pair,
  position proportional to the rate differential.
- **Mean reversion**: fade short-term moves away from the 20-day
  average (a small sleeve, so the book is not all trend).

## Backtest and portfolio construction

- `backtest.py`: positions apply from the next day (no look-ahead),
  costs are charged per unit of turnover in basis points, and
  positions can be scaled to a 10% volatility target.
- `portfolio.py`: strategies are combined with equal-risk-contribution
  (risk-parity) weights from the covariance of strategy returns.
- Metrics reported per book: CAGR, annualised volatility, Sharpe,
  Sortino, maximum drawdown, and Calmar.

## Equity factor risk (new, Nov 2026 — built for a JPMorgan Equity Portfolio Management / Model Risk Management role)

- `equity_factor_risk.py`: Axioma-style factor-risk analytics for an equity book.
  - `generate_equity_panel`: seeded synthetic panel of 40 stocks over 504 days, built from known
    Market / Size / Value / Momentum / Quality factor betas plus idiosyncratic noise.
  - `estimate_factor_betas`: OLS factor betas, alpha, R-squared and residual volatility per stock.
  - `tracking_error`: annualised volatility of active returns vs a benchmark.
  - `factor_risk_decomposition`: splits portfolio variance into factor risk and stock-specific risk,
    with each factor's risk contribution.
  - `portfolio_risk_summary`: one-page PM risk summary — total/factor/specific vol, tracking error,
    top factor tilts, concentration (Herfindahl), largest positions, sector exposures.
  - `governance_checks`: SR 11-7 style checks on the risk model itself — missing data, stale factors,
    low explanatory power, residual autocorrelation (Durbin-Watson), beta stability across halves,
    factor collinearity — each reported pass / warn / fail.
- The research report (`python -m sys_signal_research`) now includes an `equity_factor_risk` section
  with the equal-weighted book's vols, tracking error, top tilts and governance statuses.
- `tests/test_equity_factor_risk.py` — 9 tests: seeded reproducibility, beta recovery vs ground truth,
  tracking-error edge cases, variance additivity, summary completeness, governance pass on a clean
  panel and fail on a constant factor / gappy data.

## Cross-sectional equity alpha research (new, Nov 2026 — built for a Point72 Cubist Quantitative Researcher role)

- `equity_alpha.py`: the workflow a systematic-equities researcher runs on a new alpha idea — build the signal from point-in-time data only, measure its information coefficient, check how fast the edge decays with execution delay, and backtest a cost-aware long-short book.
  - `generate_equity_alpha_panel`: seeded synthetic panel of 40 stocks over 504 days. Returns are built from a known structure — a persistent drift tied to each stock's value and quality characteristics plus a stock-specific part, a market factor, and idiosyncratic noise — so the signals have a real (seeded) edge to discover. The drift is deliberately strong (about 22% annual cross-sectional dispersion) so a two-year, 40-stock panel can detect it; the point is to exercise the research tooling, not to claim a tradable edge.
  - Signals: 12-1 cross-sectional momentum (trailing return skipping the most recent month, z-scored each day), value (book-to-price) and quality (profitability) characteristics, plus an equal-weighted composite.
  - `information_coefficient`: daily rank IC vs forward returns, with mean IC, standard deviation, t-statistic and hit rate. On the seeded panel: momentum IC 0.042 (t = 4.3), value 0.049 (t = 6.6), quality 0.021 (t = 2.9), composite 0.052 (t = 7.7).
  - `signal_decay`: composite IC at 1/5/10/20-day lags — 0.052, 0.051, 0.050, 0.049. The edge is a persistent drift, so it decays slowly; a fast-fading signal would show up here as a collapse by lag 5.
  - `long_short_backtest`: daily long-short quintile book (top 20% long, bottom 20% short, equal-weighted, signal applied from the next day — no look-ahead), turnover charged at 5 bps. On the seeded panel: 46% CAGR, 7.3% annualised volatility, Sharpe 5.3, maximum drawdown −5.5%, mean daily turnover 4.5%. The high Sharpe is the seeded drift doing its job, not a market claim.
  - `alpha_report`: one-call summary of ICs, decay and backtest metrics.
- `tests/test_equity_alpha.py` — 11 tests: seeded reproducibility, cross-sectional standardisation, IC recovery vs the known drift, cost sensitivity (higher costs lower net returns; zero cost means net equals gross), dollar-neutral positions, and the full report.
- No real market data is used anywhere in this module, and nothing here claims a live return or any affiliation with Point72 or Cubist.

## Interest-rate swap curve research (new, Nov 2026 — built for an AQR Capital Quantitative Research Analyst role)

- `swaps.py`: a synthetic 2y / 5y / 10y swap curve, seeded and mean-reverting around 3.50% / 3.80% / 4.05%, with a shared curve factor so tenors move together.
  - `curve_slope`: 10y minus 2y in basis points (mean 44.5 bps on the seeded curve).
  - `swap_carry_signal`: roll-down carry — receive fixed when the curve is steep, position proportional to the slope (100 bps is a full position).
  - `swap_rate_momentum`: 10y rate trend — falling rates mean receive fixed, scaled by the move's strength vs its own history.
  - `swap_strategy_returns`: daily P&L for a receive-fixed / pay-fixed position applied from the next day (no look-ahead): duration gain when the 10y rate falls (7.5y duration proxy) plus carry accrual from the slope.
  - `swaps_report`: one-call summary — curve shape, mean position, Sharpe, CAGR, vol, max drawdown, mean daily carry. On the seeded curve: mean position 0.22, Sharpe −0.34, CAGR −0.65%, max drawdown −9.1%. The carry alone does not beat rate noise on this seeded curve, and the report says so — the point is the research tooling, not a tradable edge.
- The research report (`python -m sys_signal_research`) now includes a `swaps` section with the same figures.
- `tests/test_swaps.py` — 11 tests: seeded reproducibility, curve shape and sane rates, slope arithmetic, carry signal bounds and slope direction, momentum bounds and direction, P&L gains when rates fall for receive-fixed, carry accrual arithmetic, one-day position lag, and the full report.
- No real market data is used anywhere in this module, and nothing here claims a live return or any affiliation with AQR.

## Volatility, dispersion and transaction-cost research (new, Dec 2026 — built for a Millennium Quant Analyst Program role)

- `vol_cost.py`: the program's risk/volatility-modeling, dispersion-theme and transaction-cost-modeling work.
  - `ewma_volatility`: RiskMetrics-style EWMA annualised vol forecast (21-day halflife), lagged one day so there is no look-ahead.
  - `vol_forecast_accuracy`: scores the forecast against trailing realised vol — bias, RMSE and correlation per instrument, so the vol model's quality is judged, not assumed.
  - `cross_sectional_dispersion`: daily cross-sectional standard deviation of returns across the futures/FX panel — the raw input to a dispersion trade.
  - `dispersion_signal`: z-scored dispersion vs its own 63-day history, clipped to [-1, 1]; long dispersion when dispersion is high vs history.
  - `dispersion_pnl`: toy P&L for the dispersion position on synthetic data (position earns the day-to-day change in dispersion, applied next day); a research proxy for signal timing, not a tradable strategy.
  - `transaction_cost_bps`: per-trade cost in bps = half the bid-ask spread + square-root market impact (`impact_coeff * sqrt(trade_notional / ADV)`); `estimate_trade_costs` applies it to a trade series.
  - `vol_cost_report`: one-call summary — vol-forecast accuracy per instrument, mean dispersion, dispersion-signal hit rate and the cost model's bill for a sample 1%-of-ADV trade.
- The research report (`python -m sys_signal_research`) now includes a `vol_cost` section with the same figures.
- `tests/test_vol_cost.py` — 11 tests: EWMA annualisation and bounds, no look-ahead, forecast-accuracy sanity, dispersion positivity, signal bounds and warm-up, next-day position application, cost-model arithmetic (spread-only at zero size, square-root growth with participation), bad-input rejection, trade-cost totals, and the full report.

## Fund-flow and crowding research (new, Dec 2026 — built for the Millennium Quant Analyst Program role)

- `flows.py`: the program's flows theme — the last quant theme the project did not yet model.
  - `generate_fund_flows`: seeded synthetic daily net fund flows per instrument ($m/day), an AR(1) around zero with a roughly one-month episode length.
  - `flow_momentum_signal`: trailing 63-day cumulative flow, z-scored against its own 252-day history and clipped to [-1, 1]; follows persistent flows, uses only data up to day *t*.
  - `crowding`: trailing 63-day average pairwise correlation of instrument returns — the crowding proxy; crowded trades move together, so the number rises toward 1.
  - `crowding_flag`: flags days where crowding is at or above 0.5.
  - `flow_signal_hit_rate`: share of days the lagged flow signal gets the next day's return sign right, reported honestly even when it is near 0.5.
  - `flows_report`: one-call summary — mean daily flow per instrument, flow-signal hit rate, mean and max crowding, share of crowded days.
- The research report (`python -m sys_signal_research`) now includes a `flows` section with the same figures.
- `tests/test_flows.py` — 7 tests: seeded reproducibility, signal bounds and warm-up, no look-ahead, crowding bounds and variation, flag/threshold agreement, hit rate as a share, and the full report.
- No real fund-flow data is used anywhere in this module, and nothing here claims a live return.

## Research-result validation (new, Dec 10, 2026 — built for an AQR Quantitative Researcher, Global Stock Selection role)

- `research_validation.py`: the independent statistical-rigor check on a
  signal's evidence, separate from building the signal itself.
  - `data_quality_report`: onboarding gates for a price panel — missing,
    non-positive, stale (carry-forward) and extreme-move cells counted,
    never silently cleaned; pass/warn verdict.
  - `winsorize_cross_section`: clip each day's cross-section to quantile
    bounds so outliers cannot drive a regression.
  - `fama_macbeth`: daily cross-sectional OLS of next-day returns on
    value, quality and 12-1 momentum, with Newey-West (HAC) standard
    errors on the coefficient means. Warm-up days where a signal has no
    cross-sectional variation are skipped, not treated as zero effect.
    On the seeded panel (230 usable days): value coef 0.000397,
    t = 2.64; quality coef 0.000320, t = 2.82; momentum coef 0.000192,
    t = 1.44 — momentum is not significant and the report says so.
  - `multiple_testing`: Bonferroni and Benjamini-Hochberg adjusted
    p-values across the signals tried. Value and quality survive BH
    (adjusted p = 0.0133 each); momentum does not (p = 0.151).
  - `subperiod_stability`: split-half coefficient means with sign-flip
    flags — momentum flips sign across halves (+0.000496 / -0.000113),
    value and quality do not.
  - `research_validation_report`: one-call summary; verdict `pass` only
    if data gates pass, at least one signal survives BH, and survivors
    are sign-consistent across halves. Seeded panel verdict: `pass`.
- The research report (`python -m sys_signal_research`) now includes a
  `research_validation` section with the same figures.
- `tests/test_research_validation.py` — 14 tests: clean/dirty data-quality
  gates, winsorize bounds, Newey-West lag-0 equivalence and HAC inflation
  under autocorrelation, Fama-MacBeth coefficient recovery, Bonferroni/BH
  arithmetic, sign-flip detection, end-to-end report and reproducibility.
- No real market data is used anywhere in this module, and nothing here
  claims a live return or any affiliation with AQR.

## Robust research procedures

- **Walk-forward validation** (`robustness.py`): the best momentum
  lookback is chosen in-sample for each fold and tested on the next
  fold out-of-sample, so overfitting shows up as an in-sample /
  out-of-sample Sharpe gap.
- **Cost sensitivity**: Sharpe at 0, 1, 2, 5, and 10 bps per trade.
- **Signal decay**: how fast the edge fades if execution is delayed
  1–10 days.
- **Simulated-vs-actual gap**: gross edge vs cost paid vs net return,
  with average daily turnover, so a researcher can see whether the
  idea survives realistic friction.

## How it differs from the other projects in this repo

- `cross-asset-model-validation-suite` and `model-validation-toolkit`
  validate pricing and risk models after the fact; this project builds
  and tests trading signals.
- `investment-model-governance-validator` reviews alpha/signal models
  from a second-line governance view (IC, VaR backtests, inventory);
  it never constructs a signal or runs a trading backtest.
- `vol-surface-consistency-checker` checks option volatility surfaces
  for arbitrage; `monte-carlo-xva-benchmark` prices XVA; neither is a
  systematic signal or portfolio research tool.
- `performance-measurement-engine` measures realised performance; this
  project researches signals before they trade.

## Run it

```bash
pip install -r requirements.txt
PYTHONPATH=. pytest -q
PYTHONPATH=. python -m sys_signal_research --out research_report.json
PYTHONPATH=. python run_demo.py
```

## Files

- `sys_signal_research/data.py` — seeded synthetic futures/FX prices and carry
- `sys_signal_research/equity_factor_risk.py` — equity factor exposures, tracking error, risk summary, governance checks
- `sys_signal_research/equity_alpha.py` — cross-sectional equity alpha: IC, signal decay, long-short backtest
- `sys_signal_research/swaps.py` — synthetic swap curve, roll-down carry, rate momentum, receive-fixed P&L
- `sys_signal_research/vol_cost.py` — EWMA vol forecasts and accuracy, dispersion signal, square-root transaction costs
- `sys_signal_research/flows.py` — synthetic fund flows, flow-momentum signal, crowding proxy
- `sys_signal_research/research_validation.py` — data-quality gates, Fama-MacBeth + Newey-West, multiple-testing control
- `sys_signal_research/signals.py` — momentum, crossover, carry, mean reversion
- `sys_signal_research/backtest.py` — backtester, vol targeting, risk parity, metrics
- `sys_signal_research/portfolio.py` — combine strategy backtests into one book
- `sys_signal_research/robustness.py` — walk-forward, cost sensitivity, decay, gap
- `tests/` — 11 test modules (93 tests)
- `README.md`, `requirements.txt`, `.gitignore`, `run_demo.py`

## ML predictive-model research (new, Dec 2026 — Two Sigma Quantitative Software Engineer)

- `sys_signal_research/ml_forecast.py`: quantitative software for predictive-model
  research — point-in-time features (lag returns, rolling vol, MA ratio, RSI,
  z-score; verified no look-ahead), expanding-window walk-forward ridge
  forecasting of next-day returns (folds optionally evaluated concurrently,
  identical results), out-of-sample evaluation (information coefficient with
  t-stat / p-value, hit rate), a cost-aware long/short backtest of the ML
  signal, and a versioned in-memory model registry with a serving `predict`
  stub. NumPy / pandas / SciPy only; all data synthetic and seeded.
- `tests/test_ml_forecast.py` — 9 tests: no-look-ahead feature check,
  out-of-sample-only forecasts, parallel == serial folds, metric sanity,
  perfect-forecast IC = 1, costs reduce return, registry versioning/serving,
  empty-registry and too-little-data errors. Full suite: 102 passed.

## HFT / ML alpha research (new, Dec 2026 — Optiver Quantitative Researcher, HFT/ML)

- `sys_signal_research/hft_alpha.py`: synthetic tick-level alpha research —
  latent-alpha tick simulator for futures/equities-style data, point-in-time
  microstructure features (order-book imbalance, trade-flow imbalance,
  microprice deviation, spread, realised volatility, lag return; verified
  no look-ahead), expanding-window walk-forward ridge prediction of the
  next tick return, information coefficient, latency-decay of the edge
  (0/1/2/5/10 ticks late), and a cost-aware long/short backtest paying
  half-spread plus per-trade costs. NumPy only; all data synthetic and
  seeded — no live HFT, real market data, or production claim.
- `tests/test_hft_alpha.py` — 10 tests: seeded reproducibility, no-look-ahead
  features, next-tick label, out-of-sample-only forecasts, positive IC,
  latency decay, costs reduce return, perfect-forecast IC, input guards,
  report shape.
