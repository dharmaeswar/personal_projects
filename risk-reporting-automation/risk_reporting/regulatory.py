"""Regulatory report production (FRB / FFIEC / U.S. Treasury style).

Turns the same synthetic positions, limits and stress results the daily
risk report uses into a regulatory filing pack:

- schedules: exposure, limit-utilisation and liquidity-coverage
  schedules built the way a regulatory report is built — aggregated
  from source data, one row per reporting line;
- prior-period variance analysis: every schedule line is compared with
  the prior period and flagged when it moves past a review threshold,
  with a plain-language driver note;
- data lineage: every schedule field maps to its source table/column
  and transformation, so a reviewer can trace any number back;
- process map: the production steps in order, each with an owner and
  the control that gates it.

All data is synthetic and seeded. Nothing here is a real filing, a real
regulator submission, or data from any employer.
"""

from __future__ import annotations

from dataclasses import dataclass

from .data import DESKS, Position, generate_positions
from .limits import LimitResult, aggregate_exposures
from .stress import StressResult

# A schedule line moves past review when it changes by at least this
# much versus the prior period, or by at least this many dollars.
VARIANCE_PCT_THRESHOLD = 0.10
VARIANCE_USD_THRESHOLD = 1_000_000.0


@dataclass(frozen=True)
class ScheduleRow:
    schedule: str
    line: str
    amount_usd: float
    extra: str = ""


@dataclass(frozen=True)
class VarianceRow:
    line: str
    current_usd: float
    prior_usd: float
    variance_usd: float
    variance_pct: float
    flag: str
    driver: str


@dataclass(frozen=True)
class LineageRow:
    schedule_field: str
    source_table: str
    source_column: str
    transformation: str
    owner: str


@dataclass(frozen=True)
class ProcessStep:
    step: int
    activity: str
    owner: str
    control: str


def build_schedules(limit_results: list[LimitResult],
                    stress_results: list[StressResult],
                    positions: list[Position]) -> list[ScheduleRow]:
    """Three schedules, each row traceable to source data."""
    rows: list[ScheduleRow] = []
    # Only valid rows reach a schedule: negative exposures and rows
    # for desks with no limit defined are quarantined, never reported.
    valid = [p for p in positions
             if p.exposure_usd >= 0 and p.desk in DESKS]
    desks = sorted({p.desk for p in valid})
    for desk in desks:
        desk_rows = [p for p in valid if p.desk == desk]
        rows.append(ScheduleRow(
            "A-EXPOSURES", f"{desk} — total exposure",
            round(sum(p.exposure_usd for p in desk_rows), 2),
            f"notional {sum(p.notional_usd for p in desk_rows):,.2f}; "
            f"{len(desk_rows)} trades",
        ))
    for r in limit_results:
        rows.append(ScheduleRow(
            "B-LIMITS", f"{r.desk} / {r.risk_type} — utilisation",
            round(r.exposure_usd, 2),
            f"limit {r.limit_usd:,.2f}; utilisation "
            f"{r.utilisation * 100:.1f}%; {r.status}",
        ))
    for s in stress_results:
        rows.append(ScheduleRow(
            "C-LIQUIDITY", f"{s.scenario} — coverage ratio",
            round(s.coverage_ratio, 2),
            f"liquid assets {s.liquid_assets:,.2f} vs stressed outflows "
            f"{s.stressed_outflows:,.2f}; {s.status}",
        ))
    return rows


def prior_period_results() -> list[LimitResult]:
    """Prior-period limit results from the same seeded position set.

    Same trades as the current period, each exposure moved by a small
    seeded factor (0.92–1.08), and without this period's planted large
    trades — those arrived this period, which is exactly the movement
    the variance analysis must catch. The comparison is deterministic
    and the variance it produces is real movement in the synthetic
    data, not a hand-written number.
    """
    import random

    from .data import PLANTED_POSITIONS, generate_limits

    planted_ids = {row[0] for row in PLANTED_POSITIONS}
    rng = random.Random(7)
    prior_positions = [
        Position(
            trade_id=p.trade_id,
            desk=p.desk,
            risk_type=p.risk_type,
            exposure_usd=round(p.exposure_usd * rng.uniform(0.92, 1.08), 2),
            notional_usd=p.notional_usd,
            currency=p.currency,
        )
        for p in generate_positions(seed=42)
        if p.trade_id not in planted_ids
    ]
    results, _exceptions = aggregate_exposures(
        prior_positions, generate_limits())
    return results


def variance_analysis(current: list[LimitResult],
                      prior: list[LimitResult]) -> list[VarianceRow]:
    """Compare each desk/risk-type line with the prior period."""
    prior_map = {(r.desk, r.risk_type): r.exposure_usd for r in prior}
    rows: list[VarianceRow] = []
    for r in sorted(current, key=lambda x: (x.desk, x.risk_type)):
        prior_usd = prior_map.get((r.desk, r.risk_type), 0.0)
        variance = round(r.exposure_usd - prior_usd, 2)
        pct = round(variance / prior_usd, 4) if prior_usd else 0.0
        flagged = (abs(pct) >= VARIANCE_PCT_THRESHOLD
                   or abs(variance) >= VARIANCE_USD_THRESHOLD)
        if flagged and r.status == "BREACH":
            driver = ("review: movement past threshold AND limit breach — "
                      "check new large trades in this desk/risk type")
        elif flagged:
            driver = ("review: movement past threshold — confirm the "
                      "change is real trading activity, not a data issue")
        else:
            driver = "within tolerance — no review needed"
        rows.append(VarianceRow(
            line=f"{r.desk} / {r.risk_type}",
            current_usd=r.exposure_usd,
            prior_usd=prior_usd,
            variance_usd=variance,
            variance_pct=pct,
            flag="REVIEW" if flagged else "OK",
            driver=driver,
        ))
    return rows


def data_lineage() -> list[LineageRow]:
    """Every schedule field traced to its source table and column."""
    return [
        LineageRow("A-EXPOSURES.exposure_usd", "positions",
                   "exposure_usd", "SUM grouped by desk",
                   "Regulatory Reporting"),
        LineageRow("A-EXPOSURES.notional_usd", "positions",
                   "notional_usd", "SUM grouped by desk",
                   "Regulatory Reporting"),
        LineageRow("A-EXPOSURES.trade_count", "positions",
                   "trade_id", "COUNT grouped by desk",
                   "Regulatory Reporting"),
        LineageRow("B-LIMITS.exposure_usd", "positions + limits",
                   "exposure_usd / limit_usd",
                   "SUM grouped by desk and risk type; utilisation = "
                   "exposure / limit",
                   "Regulatory Reporting"),
        LineageRow("B-LIMITS.utilisation", "limit_results",
                   "exposure_usd, limit_usd",
                   "Python aggregate reconciled to SQL aggregate; "
                   "zero-mismatch gate",
                   "Risk Data"),
        LineageRow("C-LIQUIDITY.coverage_ratio", "stress_results",
                   "liquid_assets, stressed_outflows",
                   "coverage = liquid assets / stressed outflows",
                   "Treasury"),
        LineageRow("VARIANCE.prior_usd", "positions (prior period)",
                   "exposure_usd",
                   "prior-period seed rerun, same limits and aggregation",
                   "Regulatory Reporting"),
    ]


def process_map() -> list[ProcessStep]:
    """Production steps in order, each with owner and gating control."""
    return [
        ProcessStep(1, "Ingest source feeds (positions, limits)",
                    "Data Engineering",
                    "file completeness check — row counts vs source"),
        ProcessStep(2, "Validate data contract",
                    "Regulatory Reporting",
                    "invalid rows quarantined, never dropped silently"),
        ProcessStep(3, "Aggregate into reporting schedules",
                    "Regulatory Reporting",
                    "schedule totals tie to source row sums"),
        ProcessStep(4, "Reconcile Python vs SQL aggregates",
                    "Regulatory Reporting",
                    "zero-mismatch gate before the report can proceed"),
        ProcessStep(5, "Prior-period variance analysis",
                    "Finance",
                    "lines past the 10% / $1m threshold go to review"),
        ProcessStep(6, "Review exception queue",
                    "Regulatory Reporting",
                    "every exception cleared or escalated, most severe first"),
        ProcessStep(7, "Sign-off checklist",
                    "Finance Manager",
                    "all five control steps signed before distribution"),
        ProcessStep(8, "File and distribute (FRB / FFIEC / Treasury)",
                    "Regulatory Reporting",
                    "filing archived with as-of date and preparer"),
    ]


def render_regulatory_report(as_of_date: str,
                             schedules: list[ScheduleRow],
                             variance: list[VarianceRow],
                             lineage: list[LineageRow],
                             steps: list[ProcessStep],
                             reconciliation: list[str]) -> str:
    lines = [
        "REGULATORY REPORT PRODUCTION — FRB / FFIEC / U.S. TREASURY STYLE",
        f"As of: {as_of_date}   (synthetic data — not a real filing)",
        "=" * 64,
        "",
        "SCHEDULES",
    ]
    current_schedule = ""
    for row in schedules:
        if row.schedule != current_schedule:
            current_schedule = row.schedule
            lines.append(f"  [{current_schedule}]")
        lines.append(f"    {row.line:<46}{row.amount_usd:>14,.2f}  {row.extra}")
    n_review = sum(1 for v in variance if v.flag == "REVIEW")
    lines += [
        "",
        "PRIOR-PERIOD VARIANCE ANALYSIS",
        f"Lines flagged for review: {n_review} of {len(variance)}",
    ]
    for v in variance:
        lines.append(
            f"  [{v.flag:<6}] {v.line:<28} current {v.current_usd:>12,.2f} "
            f"prior {v.prior_usd:>12,.2f} var {v.variance_usd:>12,.2f} "
            f"({v.variance_pct * 100:>6.1f}%) — {v.driver}"
        )
    lines += [
        "",
        "DATA LINEAGE (schedule field -> source)",
    ]
    for l in lineage:
        lines.append(
            f"  {l.schedule_field:<28} <- {l.source_table}.{l.source_column} "
            f"[{l.transformation}] ({l.owner})"
        )
    lines += [
        "",
        "PROCESS MAP (production steps in order)",
    ]
    for s in steps:
        lines.append(
            f"  {s.step}. {s.activity} — {s.owner} | control: {s.control}"
        )
    lines += [
        "",
        "RECONCILIATION (Python aggregates vs SQL aggregates)",
        "PASS — no mismatches" if not reconciliation
        else "FAIL — " + "; ".join(reconciliation),
        "",
        "Outputs: regulatory_schedules.csv, variance_analysis.csv, "
        "data_lineage.csv, process_map.csv — all open in Excel.",
    ]
    return "\n".join(lines) + "\n"
