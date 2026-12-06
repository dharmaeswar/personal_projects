"""Financial forecasting, planning and P&L analysis (FP&A).

Added Dec 2026 for a Senior Financial Analyst — Reporting & Insights
role: quarterly forecast updates, annual/expense planning from explicit
volume, rate, growth and transportation assumptions, P&L query support,
forecast-accuracy root-cause analysis, and business cases with trigger
metrics. All data is synthetic and seeded; nothing here is a real
company's P&L.

Method notes (kept simple on purpose, so every number is traceable):
- Forecast: same quarter last year x (1 + average year-on-year growth
  of the trailing four quarters). No black-box model.
- Variance decomposition: revenue = volume x rate, so
  volume variance = (actual volume - plan volume) x plan rate and
  rate variance = (actual rate - plan rate) x actual volume.
- Business case: payback = investment / annual benefit; NPV discounts
  the annual benefit at a flat rate over the horizon.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

UNITS = ["Stores", "Online", "Supply Chain", "Corporate"]
QUARTERS = [
    "2024Q1", "2024Q2", "2024Q3", "2024Q4",
    "2025Q1", "2025Q2", "2025Q3", "2025Q4",
]
TARGET_QUARTER = "2026Q1"

# Base quarterly revenue ($m) per unit; seeded noise keeps every run
# identical while the planted Stores 2025Q4 volume miss stays visible.
BASE_REVENUE = {
    "Stores": 520.0,
    "Online": 180.0,
    "Supply Chain": 60.0,
    "Corporate": 15.0,
}
# Quarterly volume growth baked into the history (per unit, per quarter).
GROWTH = {
    "Stores": [0.02, 0.03, 0.01, 0.04, 0.02, 0.03, 0.02, -0.06],
    "Online": [0.08, 0.09, 0.07, 0.10, 0.08, 0.09, 0.08, 0.07],
    "Supply Chain": [0.01, 0.02, 0.01, 0.02, 0.01, 0.02, 0.01, 0.02],
    "Corporate": [0.00, 0.00, 0.01, 0.00, 0.00, 0.01, 0.00, 0.00],
}


@dataclass(frozen=True)
class QuarterPnl:
    unit: str
    quarter: str
    revenue_usd_m: float
    volume_units: int
    avg_ticket_usd: float
    opex_usd_m: float

    @property
    def gross_profit_usd_m(self) -> float:
        # Fixed 32% gross margin assumption, stated here, not hidden.
        return round(self.revenue_usd_m * 0.32, 2)


def generate_quarterly_pnl(seed: int = 7) -> list[QuarterPnl]:
    """Eight synthetic quarters of P&L per business unit."""
    rng = random.Random(seed)
    rows: list[QuarterPnl] = []
    for unit in UNITS:
        revenue = BASE_REVENUE[unit]
        for i, quarter in enumerate(QUARTERS):
            revenue = round(
                revenue * (1 + GROWTH[unit][i]) * (1 + rng.uniform(-0.005, 0.005)),
                2,
            )
            volume = int(revenue * 1_000_000 / 95.0) if unit != "Corporate" else 0
            ticket = round(revenue * 1_000_000 / volume, 2) if volume else 0.0
            opex = round(revenue * (0.22 if unit != "Corporate" else 0.90), 2)
            rows.append(QuarterPnl(unit, quarter, revenue, volume, ticket, opex))
    return rows


def pl_query(rows: list[QuarterPnl], unit: str, metric: str,
             quarter: str) -> float:
    """Answer a P&L query: one metric, one unit, one quarter.

    metric is one of revenue_usd_m, volume_units, avg_ticket_usd,
    opex_usd_m, gross_profit_usd_m. Raises ValueError on an unknown
    unit, metric or quarter so a bad query never returns a silent zero.
    """
    valid_metrics = {
        "revenue_usd_m", "volume_units", "avg_ticket_usd",
        "opex_usd_m", "gross_profit_usd_m",
    }
    if metric not in valid_metrics:
        raise ValueError(f"unknown metric: {metric}")
    for row in rows:
        if row.unit == unit and row.quarter == quarter:
            return getattr(row, metric)
    raise ValueError(f"no P&L row for {unit} {quarter}")


@dataclass(frozen=True)
class ExpenseAssumptions:
    volume_growth: float  # e.g. 0.04 = +4% volume
    rate_change: float  # e.g. 0.02 = +2% unit cost / wage rate
    transport_cost_usd_m: float  # incremental transportation cost


def expense_plan(base_opex_usd_m: float,
                 assumptions: ExpenseAssumptions) -> float:
    """Expense plan from agreed assumptions: base x volume x rate + transport.

    Every input is an explicit assumption, so a plan can be challenged
    line by line instead of taken on trust.
    """
    if base_opex_usd_m < 0:
        raise ValueError("base opex must not be negative")
    planned = (
        base_opex_usd_m
        * (1 + assumptions.volume_growth)
        * (1 + assumptions.rate_change)
        + assumptions.transport_cost_usd_m
    )
    return round(planned, 2)


def quarterly_forecast(rows: list[QuarterPnl],
                       target_quarter: str = TARGET_QUARTER) -> dict[str, float]:
    """Quarterly forecast update, one revenue number per unit.

    Same quarter last year x (1 + average YoY growth of the trailing
    quarters available before the target). Seasonal (same-quarter) base
    keeps the Q4 peak and Q1 trough from being forecast as if they were
    trend. For 2026Q1 the four 2025-vs-2024 pairs are used; for 2025Q4
    the three pairs known before that quarter are used.
    """
    if target_quarter in QUARTERS:
        target_idx = QUARTERS.index(target_quarter)
    else:
        target_idx = len(QUARTERS)  # next quarter after the history
    forecasts: dict[str, float] = {}
    for unit in UNITS:
        unit_rows = {r.quarter: r for r in rows if r.unit == unit}
        yoy = []
        for i in range(max(0, target_idx - 4), target_idx):
            prior_q = QUARTERS[i - 4]
            current_q = QUARTERS[i]
            if prior_q in unit_rows and current_q in unit_rows:
                prior = unit_rows[prior_q].revenue_usd_m
                current = unit_rows[current_q].revenue_usd_m
                yoy.append((current - prior) / prior)
        avg_growth = sum(yoy) / len(yoy)
        base_q = QUARTERS[target_idx - 4]
        base = unit_rows[base_q].revenue_usd_m
        forecasts[unit] = round(base * (1 + avg_growth), 2)
    return forecasts


@dataclass(frozen=True)
class AccuracyResult:
    unit: str
    quarter: str
    forecast_usd_m: float
    actual_usd_m: float
    variance_pct: float  # (actual - forecast) / forecast
    abs_pct_error: float


def forecast_accuracy(forecasts: dict[str, float],
                      actuals: dict[str, float],
                      quarter: str) -> list[AccuracyResult]:
    """Forecast vs actual per unit, with variance and absolute error."""
    results = []
    for unit in sorted(forecasts):
        forecast = forecasts[unit]
        actual = actuals[unit]
        variance = (actual - forecast) / forecast
        results.append(AccuracyResult(
            unit, quarter, forecast, actual,
            round(variance * 100, 2), round(abs(variance) * 100, 2),
        ))
    return results


def mape(results: list[AccuracyResult]) -> float:
    """Mean absolute percentage error across the accuracy results."""
    if not results:
        raise ValueError("no accuracy results to average")
    return round(sum(r.abs_pct_error for r in results) / len(results), 2)


@dataclass(frozen=True)
class VarianceBreakdown:
    volume_variance_usd_m: float
    rate_variance_usd_m: float
    total_variance_usd_m: float
    root_cause: str  # VOLUME | RATE | MIXED


def variance_decomposition(plan_volume: int, plan_rate: float,
                           actual_volume: int,
                           actual_rate: float) -> VarianceBreakdown:
    """Split a revenue variance into volume and rate drivers.

    The larger absolute component names the root cause; if neither
    component dominates (within 10% of each other) the cause is MIXED.
    """
    volume_var = round((actual_volume - plan_volume) * plan_rate / 1_000_000, 2)
    rate_var = round((actual_rate - plan_rate) * actual_volume / 1_000_000, 2)
    total = round(volume_var + rate_var, 2)
    if abs(volume_var) == 0 and abs(rate_var) == 0:
        cause = "MIXED"
    elif abs(abs(volume_var) - abs(rate_var)) <= 0.10 * max(
        abs(volume_var), abs(rate_var)
    ):
        cause = "MIXED"
    elif abs(volume_var) > abs(rate_var):
        cause = "VOLUME"
    else:
        cause = "RATE"
    return VarianceBreakdown(volume_var, rate_var, total, cause)


@dataclass(frozen=True)
class BusinessCase:
    name: str
    investment_usd_m: float
    annual_benefit_usd_m: float
    horizon_years: int
    payback_years: float
    npv_usd_m: float
    leading_indicators: tuple[str, ...]
    final_indicators: tuple[str, ...]

    def trigger_summary(self) -> str:
        return (
            f"{self.name}: payback {self.payback_years} yrs, "
            f"NPV ${self.npv_usd_m}m over {self.horizon_years} yrs; "
            f"leading: {', '.join(self.leading_indicators)}; "
            f"final: {', '.join(self.final_indicators)}"
        )


def build_business_case(name: str, investment_usd_m: float,
                        annual_benefit_usd_m: float, horizon_years: int = 3,
                        discount_rate: float = 0.08,
                        leading_indicators: tuple[str, ...] = (
                            "pilot adoption rate", "unit cost per order"),
                        final_indicators: tuple[str, ...] = (
                            "annual opex saved", "forecast accuracy (MAPE)")) -> BusinessCase:
    """Business case tied to a strategic narrative, with trigger metrics.

    Leading indicators warn early; final indicators judge success.
    Raises ValueError on non-positive investment or benefit so a case
    with no economics cannot be built by accident.
    """
    if investment_usd_m <= 0:
        raise ValueError("investment must be positive")
    if annual_benefit_usd_m <= 0:
        raise ValueError("annual benefit must be positive")
    if horizon_years < 1:
        raise ValueError("horizon must be at least 1 year")
    payback = round(investment_usd_m / annual_benefit_usd_m, 2)
    npv = round(
        sum(annual_benefit_usd_m / (1 + discount_rate) ** year
            for year in range(1, horizon_years + 1)) - investment_usd_m,
        2,
    )
    return BusinessCase(name, investment_usd_m, annual_benefit_usd_m,
                        horizon_years, payback, npv,
                        leading_indicators, final_indicators)


def commentary(accuracy: list[AccuracyResult],
               breakdowns: dict[str, VarianceBreakdown]) -> list[str]:
    """Plain-language themes for leaders: what moved, why, what to do."""
    themes = []
    worst = min(accuracy, key=lambda r: r.variance_pct)
    themes.append(
        f"Largest forecast miss: {worst.unit} {worst.quarter} came in "
        f"{worst.variance_pct}% vs forecast "
        f"(${worst.actual_usd_m}m vs ${worst.forecast_usd_m}m)."
    )
    for unit, bd in breakdowns.items():
        themes.append(
            f"{unit} variance root cause is {bd.root_cause}: volume "
            f"${bd.volume_variance_usd_m}m, rate ${bd.rate_variance_usd_m}m."
        )
    themes.append(
        f"Overall forecast accuracy (MAPE): {mape(accuracy)}% across "
        f"{len(accuracy)} business units."
    )
    return themes
