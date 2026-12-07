"""Scenario and one-way sensitivity analysis for a capital project.

Scenario table: base / upside / downside cases built by moving every
driver together. One-way sensitivity: move one driver at a time by a fixed
percentage while the rest stay at base, and rank the drivers by the NPV
swing they cause — the tornado view an Authorization Request uses to show
which value driver matters most.
"""

from __future__ import annotations

from .cashflows import ProjectCashFlows, npv

# Multipliers applied to every driver for the upside / downside scenarios.
# Capex and opex move the opposite way (down in upside, up in downside).
SCENARIOS: dict[str, dict[str, float]] = {
    "downside": {"capex_total": 1.15, "throughput": 0.85, "margin": 0.85,
                 "fixed_opex": 1.10, "discount_rate": 1.10},
    "base": {"capex_total": 1.0, "throughput": 1.0, "margin": 1.0,
             "fixed_opex": 1.0, "discount_rate": 1.0},
    "upside": {"capex_total": 0.90, "throughput": 1.10, "margin": 1.15,
               "fixed_opex": 0.95, "discount_rate": 0.90},
}


def scenario_table(project: ProjectCashFlows) -> list[dict[str, float]]:
    """NPV and IRR for the downside / base / upside scenarios."""
    rows = []
    for name, mults in SCENARIOS.items():
        flows = project.cashflows(
            throughput=project.throughput * mults["throughput"],
            margin=project.margin * mults["margin"],
            fixed_opex=project.fixed_opex * mults["fixed_opex"],
            capex_total=project.capex_total * mults["capex_total"])
        rate = project.discount_rate * mults["discount_rate"]
        from .cashflows import irr
        try:
            project_irr = irr(flows)
        except ValueError:
            project_irr = float("nan")
        rows.append({"scenario": name, "npv": npv(flows, rate),
                     "irr": project_irr, "discount_rate": rate})
    return rows


def one_way_sensitivity(project: ProjectCashFlows,
                        pct: float = 0.10) -> list[dict[str, float]]:
    """NPV at (driver -pct) and (driver +pct) for each driver, ranked by swing.

    Capex and opex are costs: a +pct move lowers NPV, so the swing is
    reported as |NPV(high) - NPV(low)| and the ranking uses that magnitude.
    """
    base_npv = npv(project.cashflows(), project.discount_rate)
    rows = []
    for driver in ("capex_total", "throughput", "margin", "fixed_opex",
                   "discount_rate"):
        low_kwargs = {driver: getattr(project, driver) * (1.0 - pct)}
        high_kwargs = {driver: getattr(project, driver) * (1.0 + pct)}
        if driver == "discount_rate":
            npv_low = npv(project.cashflows(), project.discount_rate * (1.0 - pct))
            npv_high = npv(project.cashflows(), project.discount_rate * (1.0 + pct))
        else:
            npv_low = npv(project.cashflows(**low_kwargs), project.discount_rate)
            npv_high = npv(project.cashflows(**high_kwargs), project.discount_rate)
        rows.append({"driver": driver, "npv_low": npv_low,
                     "npv_high": npv_high, "base_npv": base_npv,
                     "swing": abs(npv_high - npv_low)})
    rows.sort(key=lambda r: r["swing"], reverse=True)
    return rows
