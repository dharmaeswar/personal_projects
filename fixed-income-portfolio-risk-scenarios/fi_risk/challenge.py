"""Independent risk-oversight challenge for a fixed-income book.

The RQA-style half of the engine: given a priced portfolio, its scenario
results and its VaR, it checks the book against the risk limits a risk
manager would defend in a risk meeting, flags breaches and near-breaches,
and builds the deep-dive summary a portfolio manager gets challenged on.

Limits are plain numbers a risk committee would set; the seeded book
breaches the duration band on purpose, so the challenge output shows a
real finding instead of an all-clear.  All data is synthetic.
"""

from __future__ import annotations

# Default limits for the seeded $90.6mm book.  A limit is a hard cap; a
# reading within 5% of a limit is a WATCH, not a pass.
DEFAULT_LIMITS = {
    "duration_min": 4.0,        # years
    "duration_max": 8.0,        # years
    "dv01_max": 100_000.0,      # dollars per 1bp
    "sector_weight_max": 0.40,  # largest single-sector weight
    "worst_scenario_loss_max": 8_000_000.0,  # dollars of loss
}


def _status(value, limit, higher_is_worse=True):
    """PASS, WATCH (within 5% of the limit) or BREACH for one reading."""
    ratio = value / limit if limit else 0.0
    if higher_is_worse:
        if ratio > 1.0:
            return "BREACH"
        if ratio > 0.95:
            return "WATCH"
        return "PASS"
    if ratio < 1.0:
        return "BREACH"
    if ratio < 1.05:
        return "WATCH"
    return "PASS"


def check_limits(portfolio, curve, scenarios, limits=None):
    """Check the book against risk limits.

    Returns a list of findings, each a dict with check, metric, value,
    limit and status.  Findings cover duration band, DV01 cap, sector
    concentration and the worst scenario loss.
    """
    limits = {**DEFAULT_LIMITS, **(limits or {})}
    findings = []

    duration = portfolio.aggregate_duration(curve)
    findings.append({
        "check": "Portfolio duration within band",
        "metric": "Effective duration (years)",
        "value": round(duration, 2),
        "limit": f"{limits['duration_min']}-{limits['duration_max']} years",
        "status": ("BREACH" if duration < limits["duration_min"]
                   or duration > limits["duration_max"]
                   else "WATCH" if duration > 0.95 * limits["duration_max"]
                   or duration < 1.05 * limits["duration_min"] else "PASS"),
    })

    dv01 = portfolio.aggregate_dv01(curve)
    findings.append({
        "check": "DV01 below cap",
        "metric": "DV01 ($ per 1bp)",
        "value": round(dv01),
        "limit": f"${limits['dv01_max']:,.0f}",
        "status": _status(dv01, limits["dv01_max"]),
    })

    sectors = portfolio.sector_breakdown(curve)
    top_sector, top_entry = max(sectors.items(),
                                key=lambda kv: kv[1]["weight"])
    findings.append({
        "check": "Largest sector weight below cap",
        "metric": f"Largest sector ({top_sector}) weight",
        "value": round(top_entry["weight"], 4),
        "limit": f"{limits['sector_weight_max']:.0%}",
        "status": _status(top_entry["weight"],
                          limits["sector_weight_max"]),
    })

    worst = min(scenarios, key=lambda s: s["pnl"])
    worst_loss = -worst["pnl"]
    findings.append({
        "check": "Worst scenario loss below cap",
        "metric": f"Worst scenario ({worst['name']}) loss",
        "value": round(worst_loss),
        "limit": f"${limits['worst_scenario_loss_max']:,.0f}",
        "status": _status(worst_loss,
                          limits["worst_scenario_loss_max"]),
    })
    return findings


def deep_dive(portfolio, curve, scenarios):
    """Deep-dive facts for a risk meeting: worst scenario, the sector
    carrying the most DV01, and the key-rate bucket driving duration."""
    worst = min(scenarios, key=lambda s: s["pnl"])
    sectors = portfolio.sector_breakdown(curve)
    top_dv01_sector, top_dv01 = max(
        sectors.items(), key=lambda kv: kv[1]["dv01"])
    key_rates = portfolio.key_rate_durations(curve)
    top_bucket, top_krd = max(key_rates.items(), key=lambda kv: kv[1])
    return {
        "worst_scenario": worst["name"],
        "worst_scenario_pnl": round(worst["pnl"]),
        "best_scenario": max(scenarios, key=lambda s: s["pnl"])["name"],
        "top_dv01_sector": top_dv01_sector,
        "top_dv01_sector_dv01": round(top_dv01["dv01"]),
        "top_key_rate_bucket": top_bucket,
        "top_key_rate_duration": round(top_krd, 2),
        "duration": round(portfolio.aggregate_duration(curve), 2),
    }


def challenge_summary(portfolio, curve, scenarios, limits=None):
    """Plain-text challenge section for the risk report."""
    findings = check_limits(portfolio, curve, scenarios, limits)
    dive = deep_dive(portfolio, curve, scenarios)
    breaches = [f for f in findings if f["status"] == "BREACH"]
    watches = [f for f in findings if f["status"] == "WATCH"]
    lines = ["INDEPENDENT RISK CHALLENGE"]
    lines.append("=" * 60)
    for f in findings:
        lines.append(f"  [{f['status']:<6}] {f['check']}: "
                     f"{f['metric']} = {f['value']} "
                     f"(limit {f['limit']})")
    lines.append("")
    lines.append(f"  Verdict: {len(breaches)} breach(es), "
                 f"{len(watches)} watch(es)")
    lines.append("")
    lines.append("  Deep dive:")
    lines.append(f"    Worst scenario: {dive['worst_scenario']} "
                 f"(${dive['worst_scenario_pnl']:,})")
    lines.append(f"    Most DV01: {dive['top_dv01_sector']} "
                 f"(${dive['top_dv01_sector_dv01']:,} per 1bp)")
    lines.append(f"    Duration driver: {dive['top_key_rate_bucket']} "
                 f"key-rate bucket ({dive['top_key_rate_duration']}y)")
    return "\n".join(lines)
