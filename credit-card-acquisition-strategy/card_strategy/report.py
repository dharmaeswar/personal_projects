"""Assemble the strategy report: experiment outcome, segment table, P&L."""
import json

from .experiments import evaluate_experiment
from .monitoring import LOSS_RATE_TARGET, drift_flags, segment_report
from .sql_checks import check_aggregates
from .strategy import CHALLENGER_POLICY, CHAMPION_POLICY, run_strategy


def build_report(applications, seed=42):
    """Run champion vs challenger, monitor, reconcile, and report."""
    champion = run_strategy(applications, CHAMPION_POLICY)
    challenger = run_strategy(applications, CHALLENGER_POLICY)
    experiment = evaluate_experiment(champion, challenger, applications)
    segments = segment_report(champion, applications)
    baseline = segment_report(challenger, applications)
    # Approval-rate difference vs the challenger policy (a policy
    # comparison, not a time drift): which segments the cutoff change hits.
    drift = drift_flags(segments, baseline)
    gaps = check_aggregates(applications, champion, segments)
    total_interest = round(sum(r["interest_income"] for r in segments), 2)
    total_charge_offs = round(sum(r["charge_offs"] for r in segments), 2)
    report = {
        "seed": seed,
        "applications": len(applications),
        "loss_rate_target": LOSS_RATE_TARGET,
        "experiment": experiment,
        "segments": segments,
        "approval_rate_vs_challenger": drift,
        "sql_reconciliation_gaps": gaps,
        "portfolio_interest_income": total_interest,
        "portfolio_charge_offs": total_charge_offs,
        "portfolio_net_revenue": round(total_interest - total_charge_offs, 2),
    }
    return report


def render_text(report):
    """Plain-text report, written next to the JSON by the demo runner."""
    lines = [
        "Credit Card Acquisition Strategy — Report",
        f"Applications: {report['applications']} (seed {report['seed']})",
        f"Loss-rate target: {report['loss_rate_target']:.1%}",
        "",
        "Champion vs challenger (A/B test):",
        f"  Champion approval rate: {report['experiment']['champion']['approval_rate']:.1%}",
        f"  Challenger approval rate: {report['experiment']['challenger']['approval_rate']:.1%}",
        f"  Champion loss rate: {report['experiment']['champion']['loss_rate']:.2%}",
        f"  Challenger loss rate: {report['experiment']['challenger']['loss_rate']:.2%}",
        f"  Expected revenue gain per approved: ${report['experiment']['expected_revenue_gain_per_approved']:.2f}",
        f"  Loss-rate p-value: {report['experiment']['loss_rate_p_value']}",
        f"  Recommendation: {report['experiment']['recommendation']}",
        f"  Reason: {report['experiment']['reason']}",
        "",
        "Segment performance (champion policy):",
    ]
    for row in report["segments"]:
        lines.append(
            f"  {row['segment']}: {row['approved']}/{row['applications']} approved "
            f"({row['approval_rate']:.1%}), loss {row['loss_rate']:.2%}, "
            f"avg line ${row['avg_credit_line']:,.2f}, "
            f"net revenue ${row['net_revenue']:,.2f}"
            + ("  [LOSS BREACH]" if row["loss_rate_breach"] else "")
        )
    lines += [
        "",
        f"Portfolio interest income: ${report['portfolio_interest_income']:,.2f}",
        f"Portfolio charge-offs: ${report['portfolio_charge_offs']:,.2f}",
        f"Portfolio net revenue: ${report['portfolio_net_revenue']:,.2f}",
        f"SQL reconciliation gaps: {len(report['sql_reconciliation_gaps'])}",
    ]
    for gap in report["sql_reconciliation_gaps"]:
        lines.append(f"  GAP: {gap}")
    return "\n".join(lines) + "\n"


def write_report(report, out_dir):
    """Write strategy_report.txt and strategy_report.json into out_dir."""
    import os

    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "strategy_report.txt"), "w") as f:
        f.write(render_text(report))
    with open(os.path.join(out_dir, "strategy_report.json"), "w") as f:
        json.dump(report, f, indent=2)
