"""Project cash flows, NPV, IRR and payback for a capital project.

Cash-flow convention: year 0 is the first construction year. Capex is spent
over the construction years, operations start the year after construction,
and the project runs for a fixed operating life. Operating cash flow in year
t is:

    (throughput * margin - fixed_opex) * (1 - tax_rate)
        + tax_rate * depreciation

with straight-line depreciation over the operating life on total capex.
All money figures are in $ millions unless stated otherwise.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ProjectCashFlows:
    """Inputs for one capital project (synthetic demo values by default)."""

    capex_total: float = 220.0          # $mm, spent over construction_years
    construction_years: int = 2
    operating_years: int = 15
    throughput: float = 24.0            # thousand barrels/day of added capacity
    margin: float = 11.50               # $/barrel gross margin
    fixed_opex: float = 48.0            # $mm per operating year
    tax_rate: float = 0.21
    discount_rate: float = 0.09

    def capex_schedule(self) -> list[float]:
        """Capex by year, split evenly across construction years (negative)."""
        per_year = self.capex_total / self.construction_years
        return [-per_year] * self.construction_years

    def annual_operating_cashflow(self, throughput=None, margin=None,
                                  fixed_opex=None, tax_rate=None,
                                  capex_total=None) -> float:
        """One operating year's cash flow at the given (possibly varied) drivers."""
        throughput = self.throughput if throughput is None else throughput
        margin = self.margin if margin is None else margin
        fixed_opex = self.fixed_opex if fixed_opex is None else fixed_opex
        tax_rate = self.tax_rate if tax_rate is None else tax_rate
        capex_total = self.capex_total if capex_total is None else capex_total
        depreciation = capex_total / self.operating_years
        gross = throughput * 365.0 * margin / 1000.0  # kbpd * $/bbl -> $mm/yr
        ebit = gross - fixed_opex - depreciation
        return ebit * (1.0 - tax_rate) + depreciation

    def cashflows(self, throughput=None, margin=None, fixed_opex=None,
                  tax_rate=None, capex_total=None) -> list[float]:
        """Full cash-flow series, year 0 first (capex years then operating years)."""
        capex_total = self.capex_total if capex_total is None else capex_total
        per_year = capex_total / self.construction_years
        flows = [-per_year] * self.construction_years
        for _ in range(self.operating_years):
            flows.append(self.annual_operating_cashflow(
                throughput, margin, fixed_opex, tax_rate, capex_total))
        return flows


def npv(cashflows: list[float], discount_rate: float) -> float:
    """Net present value of a cash-flow series at the discount rate."""
    return sum(cf / (1.0 + discount_rate) ** t
               for t, cf in enumerate(cashflows))


def irr(cashflows: list[float], low: float = -0.9, high: float = 10.0,
        tol: float = 1e-9, max_iter: int = 200) -> float:
    """Internal rate of return by bisection on NPV(r) = 0.

    Raises ValueError when NPV does not change sign across the bracket
    (no IRR exists, e.g. all-positive or all-negative cash flows).
    """
    flo, fhi = npv(cashflows, low), npv(cashflows, high)
    if flo == 0.0:
        return low
    if fhi == 0.0:
        return high
    if (flo > 0) == (fhi > 0):
        raise ValueError("NPV does not change sign in the IRR bracket")
    for _ in range(max_iter):
        mid = 0.5 * (low + high)
        fm = npv(cashflows, mid)
        if abs(fm) < tol or (high - low) < tol:
            return mid
        if (fm > 0) == (flo > 0):
            low, flo = mid, fm
        else:
            high = mid
    return 0.5 * (low + high)


def payback_period(cashflows: list[float]) -> float | None:
    """First year (fractional) when cumulative undiscounted cash flow turns >= 0."""
    cum = 0.0
    for t, cf in enumerate(cashflows):
        prev = cum
        cum += cf
        if cum >= 0.0 and cf > 0:
            return (t - 1) + (-prev / cf)
    return None


def discounted_payback_period(cashflows: list[float],
                              discount_rate: float) -> float | None:
    """First year (fractional) when cumulative discounted cash flow turns >= 0."""
    cum = 0.0
    for t, cf in enumerate(cashflows):
        prev = cum
        dcf = cf / (1.0 + discount_rate) ** t
        cum += dcf
        if cum >= 0.0 and dcf > 0:
            return (t - 1) + (-prev / dcf)
    return None
