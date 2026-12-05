"""Safety-stock and service-level planning for inventory–demand allocation.

Added Dec 5, 2026 for the Target — Sr Applied Data Scientist, Supply Chain
Optimization application (Req R0000481613): the JD asks for supply-chain
optimization across inventory, distribution and fulfillment, with
mathematical models ranging from mixed-integer programming to stochastic
methods. This module answers the inventory-planning half of that question:
how much safety stock should each SKU–region carry, and at which service
level does the holding cost stop paying for itself?

Method (standard operations-research formulas, all on synthetic data):
- Weekly demand variability is the residual standard deviation of each
  style–region series around a 4-week rolling mean, the same estimator the
  Monte Carlo simulation in ``simulate.py`` uses.
- Lead time is the home-FC transit time from ``optimize.LEAD_TIME_DAYS``
  (1 day for the home FC in every region), converted to weeks.
- Safety stock = z * sigma_weekly * sqrt(lead time in weeks), where z is
  the standard-normal quantile for the target cycle service level.
- Reorder point = mean weekly demand * lead time + safety stock.
- Expected shortage per replenishment cycle uses the standard normal loss
  function L(z) = phi(z) - z * (1 - Phi(z)), scaled by sigma over lead time.
- The recommended service level per style–region is the one minimising
  holding cost + expected stockout cost — the cost tradeoff the JD's
  "tradeoffs between model granularity and business impact" language points
  at — not simply the highest level.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import norm

from .data_gen import HOME_FC, REGIONS, STOCKOUT_PENALTY
from .optimize import LEAD_TIME_DAYS

# Holding cost per unit per week (USD) for the cost tradeoff. A demo
# assumption, stated here rather than buried in the code.
HOLDING_COST_PER_UNIT_WEEK = 0.50


def demand_sd(history: pd.DataFrame) -> dict:
    """Residual standard deviation per style–region around a 4-week rolling mean."""
    sds = {}
    for (style, region), sub in history.groupby(["style", "region"]):
        s = sub.sort_values("week")["demand"].astype(float)
        resid = s - s.rolling(4, center=True).mean()
        sds[(style, region)] = float(np.nanstd(resid)) or float(s.std() * 0.1)
    return sds


def safety_stock(sd_weekly: float, lead_time_weeks: float, service_level: float) -> float:
    """z * sigma * sqrt(L): buffer stock for a target cycle service level."""
    if sd_weekly <= 0 or lead_time_weeks <= 0:
        return 0.0
    z = float(norm.ppf(service_level))
    return float(z * sd_weekly * np.sqrt(lead_time_weeks))


def expected_shortage_per_cycle(sd_weekly: float, lead_time_weeks: float,
                                service_level: float) -> float:
    """Expected unmet units per replenishment cycle: sigma_L * L(z)."""
    if sd_weekly <= 0 or lead_time_weeks <= 0:
        return 0.0
    z = float(norm.ppf(service_level))
    loss = float(norm.pdf(z) - z * (1.0 - norm.cdf(z)))
    return float(sd_weekly * np.sqrt(lead_time_weeks) * loss)


def reorder_point(mean_weekly_demand: float, lead_time_weeks: float,
                  safety_stock_units: float) -> float:
    """Mean demand over lead time plus safety stock."""
    return float(mean_weekly_demand * lead_time_weeks + safety_stock_units)


def service_level_table(history: pd.DataFrame, forecast: pd.DataFrame,
                        service_levels: tuple[float, ...] = (0.90, 0.95, 0.98),
                        holding_cost_per_unit_week: float = HOLDING_COST_PER_UNIT_WEEK,
                        stockout_penalty: float = STOCKOUT_PENALTY) -> pd.DataFrame:
    """One row per style–region × service level with stock and cost numbers.

    ``forecast`` is the output of ``forecast.forecast_all`` (forecast_week1
    is the mean weekly demand used here). Lead time is the home-FC transit
    time for the region.
    """
    sds = demand_sd(history)
    rows = []
    for _, row in forecast.iterrows():
        style, region = row["style"], row["region"]
        mean_weekly = float(row["forecast_week1"])
        sd = sds[(style, region)]
        lead_days = LEAD_TIME_DAYS[(HOME_FC[region], region)]
        lead_weeks = lead_days / 7.0
        for level in service_levels:
            ss = safety_stock(sd, lead_weeks, level)
            rop = reorder_point(mean_weekly, lead_weeks, ss)
            shortage = expected_shortage_per_cycle(sd, lead_weeks, level)
            holding_cost = holding_cost_per_unit_week * ss
            stockout_cost = stockout_penalty * shortage
            rows.append({
                "style": style,
                "region": region,
                "service_level": float(level),
                "mean_weekly_demand": round(mean_weekly, 1),
                "demand_sd_weekly": round(sd, 1),
                "lead_time_days": lead_days,
                "safety_stock_units": round(ss, 1),
                "reorder_point_units": round(rop, 1),
                "expected_shortage_per_cycle": round(shortage, 2),
                "holding_cost_per_week": round(holding_cost, 2),
                "expected_stockout_cost_per_cycle": round(stockout_cost, 2),
                "total_cost": round(holding_cost + stockout_cost, 2),
            })
    return pd.DataFrame(rows)


def recommended_service_levels(table: pd.DataFrame) -> pd.DataFrame:
    """Cheapest service level per style–region (holding + expected stockout cost)."""
    out = []
    for (style, region), sub in table.groupby(["style", "region"]):
        best = sub.loc[sub["total_cost"].idxmin()]
        out.append({
            "style": style,
            "region": region,
            "recommended_service_level": float(best["service_level"]),
            "safety_stock_units": float(best["safety_stock_units"]),
            "reorder_point_units": float(best["reorder_point_units"]),
            "total_cost": float(best["total_cost"]),
        })
    return pd.DataFrame(out).sort_values(["style", "region"]).reset_index(drop=True)
