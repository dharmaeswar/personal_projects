# Daily Liquidity Risk Monitoring Report

Synthetic cleared energy portfolio (WTI / Brent / NatGas futures and options).
Initial margin: $183,876.14. Liquid resources: $300,000.00.

## Volatility — GARCH(1,1) fit on 1,000 seeded daily returns

- alpha 0.08, beta 0.88, omega 0.00000817
- Long-run daily vol 1.4294%, forecast next-day vol 1.1910% (18.91% annualised)

## Tail risk — peaks-over-threshold EVT on the loss series

- Threshold (95th pct loss): $36,777.11 over 49 exceedances
- Tail index xi 0.2288; 99% VaR $52,903.83; 99% Expected Shortfall $68,598.42
- Historical-simulation 99% 1-day VaR $52,403.93 (cross-check)

## Liquidity stress test — variation-margin calls vs liquid resources

- price -20%, vol +50%: VM call $160,484.62, LCR 1.87x, funding gap $0.00 — covered
- price +20%, vol +50%: VM call $0.00, LCR n/a (no call), funding gap $0.00 — covered
- price -10%, vol +100%: VM call $71,211.80, LCR 4.21x, funding gap $0.00 — covered
- price -30%, vol unchanged: VM call $240,021.86, LCR 1.25x, funding gap $0.00 — covered

Worst outflow $240,021.86; worst LCR 1.25x; worst funding gap $0.00.
Any breach: False.
