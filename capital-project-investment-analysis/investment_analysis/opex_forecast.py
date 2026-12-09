"""Operating-expense budget and forecast for a Strategic Finance partner org.

The monthly close work a Strategic Finance Analyst does for the orgs they
partner with: compare actual opex against the approved budget, read the
trend, forecast the rest of the year, check how accurate the last forecast
was, and run the quality-control checks that keep the forecast model honest
(missing months, oversized variances, a stale forecast).

All money figures are in $ thousands unless stated otherwise. All demo
data is synthetic and seeded in code; no real company, org, or spend data
appears anywhere.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class OrgOpex:
    """One org's opex picture: monthly actuals and budget, plus the forecast
    the team made at the start of the year (used to score forecast accuracy).
    """

    org: str
    months: tuple[str, ...] | None = None
    actuals: tuple[float, ...] = ()
    budget: tuple[float, ...] = ()
    prior_forecast: tuple[float, ...] = ()

    def __post_init__(self) -> None:
        if self.months is None:
            object.__setattr__(
                self, "months",
                tuple(f"M{i + 1}" for i in range(len(self.actuals))))
        if not (len(self.actuals) == len(self.budget)
                == len(self.months)):
            raise ValueError("actuals, budget and months must line up")
        if self.prior_forecast and len(self.prior_forecast) != len(self.months):
            raise ValueError("prior forecast must cover the same months")
        if any(a < 0 for a in self.actuals):
            raise ValueError("actuals cannot be negative")


def variance(actual: float, budget: float) -> dict:
    """Dollar and percent variance of one actual against its budget.

    Positive dollars mean spend above budget. Percent is against budget;
    a zero budget with nonzero actual is reported as undefined (None).
    """
    dollars = actual - budget
    pct = (dollars / budget) if budget != 0 else None
    return {"dollars": dollars, "pct": pct}


def ytd(org: OrgOpex) -> dict:
    """Year-to-date totals and variance for one org."""
    actual_total = sum(org.actuals)
    budget_total = sum(org.budget)
    return {
        "org": org.org,
        "actual": actual_total,
        "budget": budget_total,
        **variance(actual_total, budget_total),
    }


def linear_trend_forecast(values: list[float], months_ahead: int) -> list[float]:
    """Least-squares linear trend extended `months_ahead` months.

    Fits y = a + b*x over month indices 0..n-1 and extrapolates. Raises
    ValueError on fewer than 2 points or a non-positive horizon.
    """
    if len(values) < 2:
        raise ValueError("need at least 2 points to fit a trend")
    if months_ahead <= 0:
        raise ValueError("months_ahead must be positive")
    n = len(values)
    mean_x = (n - 1) / 2.0
    mean_y = sum(values) / n
    sxx = sum((x - mean_x) ** 2 for x in range(n))
    sxy = sum((x - mean_x) * (y - mean_y)
              for x, y in enumerate(values))
    slope = sxy / sxx
    intercept = mean_y - slope * mean_x
    return [intercept + slope * (n + k) for k in range(months_ahead)]


def moving_average(values: list[float], window: int = 3) -> float:
    """Mean of the last `window` values (the run-rate a planner watches)."""
    if window <= 0:
        raise ValueError("window must be positive")
    if len(values) < window:
        raise ValueError("not enough values for the window")
    return sum(values[-window:]) / window


def mape(actuals: list[float], forecasts: list[float]) -> float:
    """Mean absolute percentage error between actuals and forecasts.

    Months with a zero actual are skipped (the percentage is undefined);
    raises ValueError if nothing is left to score or the series differ
    in length.
    """
    if len(actuals) != len(forecasts):
        raise ValueError("actuals and forecasts must line up")
    errors = [abs(a - f) / a for a, f in zip(actuals, forecasts) if a != 0]
    if not errors:
        raise ValueError("no nonzero actuals to score")
    return sum(errors) / len(errors)


def forecast_quality_checks(org: OrgOpex, variance_threshold: float = 0.10,
                            mape_threshold: float = 0.08) -> list[str]:
    """Quality-control flags for one org's forecast model.

    Returns a list of plain-word flags (empty means the model passes):
    a month where actuals beat the budget by more than the variance
    threshold, a prior forecast whose MAPE is above the accuracy
    threshold, and a forecast that covers fewer months than the actuals
    (a stale or incomplete forecast).
    """
    flags: list[str] = []
    for month, actual, budget in zip(org.months, org.actuals, org.budget):
        v = variance(actual, budget)
        if v["pct"] is not None and abs(v["pct"]) > variance_threshold:
            direction = "over" if v["pct"] > 0 else "under"
            flags.append(
                f"{org.org} {month}: actual ${actual:,.0f}k is "
                f"{abs(v['pct']):.1%} {direction} budget "
                f"(${budget:,.0f}k) — beyond the "
                f"{variance_threshold:.0%} review threshold")
    if org.prior_forecast:
        score = mape(list(org.actuals), list(org.prior_forecast))
        if score > mape_threshold:
            flags.append(
                f"{org.org}: prior forecast MAPE {score:.1%} is above the "
                f"{mape_threshold:.0%} accuracy threshold — reforecast "
                "the drivers before the next review")
    if org.prior_forecast and len(org.prior_forecast) < len(org.actuals):
        flags.append(f"{org.org}: prior forecast is stale — it covers "
                     "fewer months than the actuals")
    return flags


def build_opex_summary(orgs: list[OrgOpex], forecast_months: int = 3
                       ) -> dict:
    """Full-year opex picture per org plus the consolidated total.

    The full-year forecast is year-to-date actuals plus the linear-trend
    forecast for the remaining months; the full-year variance compares
    that forecast against the full-year budget (actuals months plus the
    budget for the remaining months).
    """
    org_rows = []
    for org in orgs:
        totals = ytd(org)
        trend = linear_trend_forecast(list(org.actuals), forecast_months)
        full_year_forecast = totals["actual"] + sum(trend)
        remaining_budget = sum(org.budget) / len(org.budget) * forecast_months
        full_year_budget = totals["budget"] + remaining_budget
        accuracy = (mape(list(org.actuals), list(org.prior_forecast))
                    if org.prior_forecast else None)
        org_rows.append({
            "org": org.org,
            "ytd_actual": totals["actual"],
            "ytd_budget": totals["budget"],
            "ytd_variance": totals["dollars"],
            "ytd_variance_pct": totals["pct"],
            "run_rate_3mo": moving_average(list(org.actuals)),
            "forecast_next_months": trend,
            "full_year_forecast": full_year_forecast,
            "full_year_budget": full_year_budget,
            "full_year_variance": full_year_forecast - full_year_budget,
            "forecast_mape": accuracy,
            "qc_flags": forecast_quality_checks(org),
        })
    total = {
        "ytd_actual": sum(r["ytd_actual"] for r in org_rows),
        "ytd_budget": sum(r["ytd_budget"] for r in org_rows),
        "full_year_forecast": sum(r["full_year_forecast"] for r in org_rows),
        "full_year_budget": sum(r["full_year_budget"] for r in org_rows),
    }
    total["ytd_variance"] = total["ytd_actual"] - total["ytd_budget"]
    total["full_year_variance"] = (total["full_year_forecast"]
                                   - total["full_year_budget"])
    return {"orgs": org_rows, "total": total,
            "forecast_months": forecast_months}


def demo_orgs() -> list[OrgOpex]:
    """Synthetic Jan–Sep opex for three partner orgs ($ thousands).

    People & Workplace runs above budget on hiring-linked spend; Legal
    runs close to plan with one lumpy month; Finance runs slightly under.
    Prior forecasts are the start-of-year plan numbers, so MAPE scores
    how well the year started against how it actually ran.
    """
    return [
        OrgOpex(
            org="People & Workplace",
            months=("Jan", "Feb", "Mar", "Apr", "May", "Jun",
                    "Jul", "Aug", "Sep"),
            actuals=(412.0, 428.0, 441.0, 455.0, 468.0, 482.0,
                     497.0, 511.0, 526.0),
            budget=(410.0, 415.0, 420.0, 425.0, 430.0, 435.0,
                    440.0, 445.0, 450.0),
            prior_forecast=(408.0, 414.0, 420.0, 426.0, 432.0, 438.0,
                            444.0, 450.0, 456.0),
        ),
        OrgOpex(
            org="Legal",
            months=("Jan", "Feb", "Mar", "Apr", "May", "Jun",
                    "Jul", "Aug", "Sep"),
            actuals=(178.0, 182.0, 176.0, 185.0, 241.0, 188.0,
                     183.0, 190.0, 186.0),
            budget=(180.0, 180.0, 180.0, 185.0, 185.0, 185.0,
                    190.0, 190.0, 190.0),
            prior_forecast=(180.0, 180.0, 180.0, 185.0, 185.0, 185.0,
                            190.0, 190.0, 190.0),
        ),
        OrgOpex(
            org="Finance",
            months=("Jan", "Feb", "Mar", "Apr", "May", "Jun",
                    "Jul", "Aug", "Sep"),
            actuals=(252.0, 248.0, 255.0, 249.0, 253.0, 247.0,
                     251.0, 246.0, 250.0),
            budget=(260.0, 260.0, 260.0, 260.0, 260.0, 260.0,
                    260.0, 260.0, 260.0),
            prior_forecast=(258.0, 258.0, 258.0, 258.0, 258.0, 258.0,
                            258.0, 258.0, 258.0),
        ),
    ]
