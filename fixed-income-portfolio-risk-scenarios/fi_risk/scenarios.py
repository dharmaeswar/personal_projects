"""Named rate and spread scenarios for a fixed-income portfolio.

Each scenario reprices the whole book under a shifted curve and/or a
sector spread move and reports the portfolio P&L.  Scenarios mirror the
work an Investment Solutions team runs for clients: parallel and curve-
shape moves, credit-spread widening, and an MBS prepayment surge (faster
prepayments shorten the effective life of pass-throughs).
"""

from __future__ import annotations


def run_scenarios(portfolio, curve, scenarios=None):
    """Reprice the portfolio under each named scenario.

    Returns a list of dicts with name, pnl, pnl_pct and market value,
    sorted from worst loss to best gain.
    """
    scenarios = scenarios if scenarios is not None else SCENARIOS
    base_mv = portfolio.market_value(curve)
    results = []
    for name, spec in scenarios.items():
        shifted = curve
        if "curve_shift" in spec:
            shifted = curve.shifted(bps=spec["curve_shift"][0],
                                    shape=spec["curve_shift"][1])
        spreads = spec.get("spread_shifts", {})
        prepay_factor = spec.get("mbs_prepay_factor", 1.0)
        new_mv = 0.0
        for bond in portfolio.bonds:
            spread = bond.spread_bp + spreads.get(bond.sector, 0.0)
            mat = bond.maturity_years
            if bond.sector == "Agency MBS" and prepay_factor != 1.0:
                mat = bond.maturity_years * prepay_factor
            price = bond.price(shifted, spread_bp=spread,
                               maturity_years=mat)
            new_mv += price / 100.0 * bond.face
        pnl = new_mv - base_mv
        results.append({
            "name": name,
            "pnl": pnl,
            "pnl_pct": pnl / base_mv,
            "market_value": new_mv,
        })
    results.sort(key=lambda r: r["pnl"])
    return results


SCENARIOS = {
    "Parallel +100bp": {"curve_shift": (100.0, "parallel")},
    "Parallel -100bp": {"curve_shift": (-100.0, "parallel")},
    "Steepener (+100bp long end)": {"curve_shift": (100.0, "steepener")},
    "Flattener (+100bp short end)": {"curve_shift": (100.0, "flattener")},
    "Credit spreads +50bp": {
        "spread_shifts": {"Investment Grade Corporate": 50.0,
                          "Agency MBS": 25.0, "Municipal": 50.0}},
    "Credit spreads +100bp": {
        "spread_shifts": {"Investment Grade Corporate": 100.0,
                          "Agency MBS": 50.0, "Municipal": 100.0}},
    "Credit spreads +200bp (severe)": {
        "spread_shifts": {"Investment Grade Corporate": 200.0,
                          "Agency MBS": 100.0, "Municipal": 200.0}},
    "MBS prepayment surge": {"mbs_prepay_factor": 0.75,
                             "spread_shifts": {"Agency MBS": 75.0}},
    "Rates -100bp + spreads +50bp": {
        "curve_shift": (-100.0, "parallel"),
        "spread_shifts": {"Investment Grade Corporate": 50.0,
                          "Agency MBS": 25.0, "Municipal": 50.0}},
}
