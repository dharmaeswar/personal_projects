"""Fixed-Income Portfolio Risk & Scenario Analysis Engine.

A portfolio-level risk engine for an Investment Solutions team: it loads
a multi-sector fixed-income book (Treasuries, investment-grade
corporates, agency MBS, municipals), prices every bond off a bootstrapped
yield curve, and reports portfolio risk, yield-curve and credit-spread
scenario P&L, historical VaR / expected shortfall, and a stress-loss
capital view.  Python standard library only; all market data is synthetic
and seeded in code — no real issuer, CUSIP or market data appears anywhere.
"""

from .allocation import (allocation_summary, backtest_allocation,
                         monitor_allocation, validate_risk_forecast)
from .attribution import (backtest_dv01, decompose_scenario_pnl,
                         risk_driver_attribution)
from .challenge import challenge_summary, check_limits, deep_dive
from .bonds import Bond
from .curves import ZeroCurve, bootstrap_curve
from .portfolio import Portfolio, load_portfolio
from .pretrade import (evaluate_trade, implied_spread,
                       load_market_prices, pnl_attribution,
                       relative_value_screen, seeded_spread_history,
                       spread_zscore, trade_flow_summary)
from .scenarios import run_scenarios
from .var import historical_var, capital_summary
from .report import build_report, render_text, render_json
