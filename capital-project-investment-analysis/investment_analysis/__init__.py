"""Capital-project investment analysis: DCF, NPV/IRR, Monte Carlo, sensitivity.

Models a single capital project the way a Strategic Finance Analyst would
for an Authorization Request: a capex schedule, operating cash flows driven
by throughput and margin, tax and depreciation, then NPV, IRR and payback.
A Monte Carlo layer varies the key value drivers to show the range of
returns, and a sensitivity layer ranks the drivers by NPV impact.

All data is synthetic and seeded in code. No real company, project, or
market data appears anywhere, and nothing here was used in production or by
any real company. It is not a Marathon Petroleum system and claims no
affiliation.
"""

from .cashflows import ProjectCashFlows, npv, irr, payback_period, discounted_payback_period
from .montecarlo import simulate_returns, summarize_simulation
from .sensitivity import scenario_table, one_way_sensitivity
from .opex_forecast import (
    OrgOpex, build_opex_summary, demo_orgs, forecast_quality_checks,
    linear_trend_forecast, mape, moving_average, variance, ytd)

__all__ = [
    "ProjectCashFlows",
    "npv",
    "irr",
    "payback_period",
    "discounted_payback_period",
    "simulate_returns",
    "summarize_simulation",
    "scenario_table",
    "one_way_sensitivity",
    "OrgOpex",
    "build_opex_summary",
    "demo_orgs",
    "forecast_quality_checks",
    "linear_trend_forecast",
    "mape",
    "moving_average",
    "variance",
    "ytd",
]
