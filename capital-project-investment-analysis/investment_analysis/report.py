"""Authorization-request style summary: plain-text report and CSV outputs.

The report reads like the one-page summary attached to an Authorization
Request: base-case returns, the scenario table, the Monte Carlo range of
returns, and the sensitivity ranking, each with the numbers the model
computed — no hand-typed figures.
"""

from __future__ import annotations

import csv
import io

from .cashflows import ProjectCashFlows
from .montecarlo import simulate_returns, summarize_simulation
from .sensitivity import one_way_sensitivity, scenario_table


def build_summary(project: ProjectCashFlows, trials: int = 10_000,
                  seed: int = 20261207) -> dict:
    """Compute every number the summary report shows, in one place."""
    from .cashflows import (discounted_payback_period, irr, npv,
                            payback_period)
    flows = project.cashflows()
    base_npv = npv(flows, project.discount_rate)
    base_irr = irr(flows)
    results = simulate_returns(project, trials=trials, seed=seed)
    summary = summarize_simulation(results)
    return {
        "project": project,
        "cashflows": flows,
        "npv": base_npv,
        "irr": base_irr,
        "payback": payback_period(flows),
        "discounted_payback": discounted_payback_period(
            flows, project.discount_rate),
        "scenarios": scenario_table(project),
        "sensitivity": one_way_sensitivity(project),
        "monte_carlo": summary,
    }


def render_text_report(summary: dict) -> str:
    """Plain-text Authorization Request summary."""
    p = summary["project"]
    mc = summary["monte_carlo"]
    lines = [
        "CAPITAL PROJECT INVESTMENT ANALYSIS - AUTHORIZATION REQUEST SUMMARY",
        "=================================================================",
        f"Project: refinery debottleneck, ${p.capex_total:.0f}mm capex over "
        f"{p.construction_years} years, {p.operating_years}-year operating life",
        f"Base drivers: {p.throughput:.1f} kbpd throughput, "
        f"${p.margin:.2f}/bbl margin, ${p.fixed_opex:.0f}mm/yr opex, "
        f"{p.discount_rate:.0%} discount rate",
        "",
        "BASE CASE",
        f"  NPV @ {p.discount_rate:.0%}: ${summary['npv']:,.1f}mm",
        f"  IRR: {summary['irr']:.1%}",
        f"  Payback: {summary['payback']:.1f} years "
        f"(discounted: {summary['discounted_payback']:.1f} years)",
        "",
        "SCENARIOS",
    ]
    for row in summary["scenarios"]:
        lines.append(f"  {row['scenario']:<9} NPV ${row['npv']:>9,.1f}mm   "
                     f"IRR {row['irr']:.1%}")
    lines += [
        "",
        "MONTE CARLO - INVESTMENT RISK ANALYSIS "
        f"({int(mc['trials']):,} trials, seeded)",
        f"  NPV  P10 ${mc['npv_p10']:,.1f}mm   P50 ${mc['npv_p50']:,.1f}mm   "
        f"P90 ${mc['npv_p90']:,.1f}mm",
        f"  IRR  P10 {mc['irr_p10']:.1%}   P50 {mc['irr_p50']:.1%}   "
        f"P90 {mc['irr_p90']:.1%}",
        f"  P(NPV > 0): {mc['p_npv_positive']:.1%}",
        "",
        "ONE-WAY SENSITIVITY (+/-10% per driver, ranked by NPV swing)",
    ]
    for row in summary["sensitivity"]:
        lines.append(f"  {row['driver']:<15} NPV low ${row['npv_low']:>9,.1f}mm   "
                     f"NPV high ${row['npv_high']:>9,.1f}mm   "
                     f"swing ${row['swing']:,.1f}mm")
    return "\n".join(lines) + "\n"


def cashflows_csv(summary: dict) -> str:
    """Year-by-year cash-flow table as CSV text."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["year", "cashflow_mm"])
    for year, cf in enumerate(summary["cashflows"]):
        writer.writerow([year, f"{cf:.2f}"])
    return buf.getvalue()
