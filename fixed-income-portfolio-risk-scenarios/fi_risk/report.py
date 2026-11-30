"""Plain-text and JSON reporting for the risk run."""

from __future__ import annotations

import json


def fmt_money(value):
    sign = "-" if value < 0 else ""
    return f"{sign}${abs(value):,.0f}"


def build_report(portfolio, curve, scenarios, var, capital):
    """Assemble the full risk report as a dict."""
    mv = portfolio.market_value(curve)
    return {
        "market_value": mv,
        "duration": portfolio.aggregate_duration(curve),
        "dv01": portfolio.aggregate_dv01(curve),
        "key_rate_durations": portfolio.key_rate_durations(curve),
        "sectors": {
            name: {"market_value": e["market_value"],
                   "weight": e["weight"], "dv01": e["dv01"],
                   "count": e["count"]}
            for name, e in portfolio.sector_breakdown(curve).items()
        },
        "scenarios": scenarios,
        "var": var,
        "capital": capital,
    }


def render_text(report):
    """Render the report as readable plain text."""
    lines = []
    lines.append("FIXED-INCOME PORTFOLIO RISK REPORT")
    lines.append("=" * 60)
    lines.append(f"Market value:      {fmt_money(report['market_value'])}")
    lines.append(f"Portfolio duration: {report['duration']:.2f} years")
    lines.append(f"Portfolio DV01:     {fmt_money(report['dv01'])} per 1bp")
    lines.append("")
    lines.append("Key-rate durations (years):")
    for bucket, value in report["key_rate_durations"].items():
        lines.append(f"  {bucket:>8}: {value:6.2f}")
    lines.append("")
    lines.append("Sector breakdown:")
    for name, entry in sorted(report["sectors"].items(),
                              key=lambda kv: -kv[1]["market_value"]):
        lines.append(
            f"  {name:<28} {fmt_money(entry['market_value']):>14} "
            f"({entry['weight']:.1%}, {entry['count']} bonds, "
            f"DV01 {fmt_money(entry['dv01'])})")
    lines.append("")
    lines.append("Scenario P&L (worst first):")
    for s in report["scenarios"]:
        lines.append(f"  {s['name']:<32} {fmt_money(s['pnl']):>14} "
                     f"({s['pnl_pct']:+.2%})")
    lines.append("")
    var = report["var"]
    lines.append("Value at Risk (1-day, seeded history):")
    lines.append(f"  VaR 95%: {fmt_money(var['var_95'])} "
                 f"({var['var_95_pct']:.2%} of MV)")
    lines.append(f"  VaR 99%: {fmt_money(var['var_99'])} "
                 f"({var['var_99_pct']:.2%} of MV)")
    lines.append(f"  Expected shortfall 99%: {fmt_money(var['es_99'])}")
    lines.append("")
    cap = report["capital"]
    lines.append("Regulatory-capital view (internal stress-loss basis):")
    lines.append(f"  Worst rate scenario: {cap['worst_rate_scenario']} "
                 f"loss {fmt_money(cap['worst_rate_loss'])}")
    lines.append(f"  Spread stress: {cap['spread_stress_scenario']} "
                 f"loss {fmt_money(cap['spread_stress_loss'])}")
    lines.append(f"  Concentration add-on: {fmt_money(cap['concentration_addon'])}")
    lines.append(f"  Capital requirement: {fmt_money(cap['requirement'])}")
    lines.append(f"  Capital held: {fmt_money(cap['capital_held'])}")
    lines.append(f"  Coverage ratio: {cap['coverage_ratio']:.2f}x")
    return "\n".join(lines) + "\n"


def render_json(report):
    return json.dumps(report, indent=2, default=float)
