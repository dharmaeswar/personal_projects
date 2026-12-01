"""Automated reporting: executive KPI scorecard (CSV) and dashboard (HTML).

The scorecard is the automated-reporting deliverable in the JD:
one row per strategy with health KPIs, peer quartile, and a plain
language recommendation. The HTML dashboard is the same data as a
visual story for leadership and governance forums.
"""

from __future__ import annotations

import csv
import html
from pathlib import Path

from .kpi import strategy_kpis, suite_kpis
from .positioning import position_all


def recommendation(kpi_row, position_row):
    """Plain-language next step for a strategy."""
    if kpi_row["health_band"] == "Strong" and position_row["quartile"] == 1:
        return "Feature in distribution materials; review capacity."
    if kpi_row["health_band"] == "At Risk":
        return "Product review: pricing, positioning, or rationalisation."
    if kpi_row["flow_rate_pct"] < 0:
        return "Investigate outflows; refresh competitive positioning."
    return "Monitor; refresh dashboard at next quarterly health check."


def build_scorecard(strategies, peer_returns):
    """Join KPIs and peer positioning into one scorecard row per strategy."""
    kpis = {k["name"]: k for k in (strategy_kpis(s) for s in strategies)}
    positions = {p["name"]: p for p in position_all(strategies, peer_returns)}
    rows = []
    for name in kpis:
        k, p = kpis[name], positions[name]
        rows.append({
            "strategy": name,
            "asset_class": k["asset_class"],
            "aum_usd_m": k["aum_usd_m"],
            "net_flow_usd_m": k["net_flow_usd_m"],
            "flow_rate_pct": k["flow_rate_pct"],
            "excess_3y_pp": k["excess_3y"],
            "sharpe_like": k["sharpe_like"],
            "expense_ratio_pct": k["expense_ratio_pct"],
            "peer_quartile": p["quartile"],
            "peer_percentile": p["percentile"],
            "health_score": k["health_score"],
            "health_band": k["health_band"],
            "recommendation": recommendation(k, p),
        })
    rows.sort(key=lambda r: -r["health_score"])
    return rows


def write_scorecard_csv(rows, path):
    """Write the scorecard to CSV (opens in Excel)."""
    path = Path(path)
    fields = ["strategy", "asset_class", "aum_usd_m", "net_flow_usd_m",
              "flow_rate_pct", "excess_3y_pp", "sharpe_like",
              "expense_ratio_pct", "peer_quartile", "peer_percentile",
              "health_score", "health_band", "recommendation"]
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    return path


def render_dashboard_html(rows, suite, path):
    """Render the executive dashboard as a single self-contained HTML file."""
    path = Path(path)
    body_rows = "\n".join(
        "<tr><td>{strategy}</td><td>{asset_class}</td>"
        "<td>{aum_usd_m:,.0f}</td><td>{net_flow_usd_m:+,.0f}</td>"
        "<td>{excess_3y_pp:+.2f}</td><td>{peer_quartile}</td>"
        "<td>{health_score:.1f}</td><td>{health_band}</td>"
        "<td>{recommendation}</td></tr>".format(**{
            k: (html.escape(str(v)) if isinstance(v, str) else v)
            for k, v in r.items()})
        for r in rows
    )
    page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Multi-Asset Product Health Dashboard</title>
<style>body{{font-family:sans-serif;margin:2em}}table{{border-collapse:collapse}}
th,td{{border:1px solid #999;padding:6px 10px;text-align:left}}th{{background:#eee}}</style>
</head><body>
<h1>Multi-Asset Product Health Dashboard</h1>
<p>Strategies: {suite["strategies"]} &middot; Total AUM: ${suite["total_aum_usd_m"]:,.0f}m
&middot; Total net flows (12m): ${suite["total_flow_usd_m"]:+,.0f}m
&middot; Mean 3y excess return: {suite["mean_excess_3y"]:+.2f}pp</p>
<table><tr><th>Strategy</th><th>Asset class</th><th>AUM ($m)</th>
<th>Net flow ($m)</th><th>3y excess (pp)</th><th>Peer quartile</th>
<th>Health score</th><th>Band</th><th>Recommendation</th></tr>
{body_rows}
</table>
<p>All data is synthetic and seeded. Quartile 1 is the top peer quartile.</p>
</body></html>
"""
    path.write_text(page, encoding="utf-8")
    return path
