"""Runner: production-reliability report for the retail data platform.

Usage: python run_reliability.py [work_dir]
Reads the real pipeline run from work/ when present (see
reliability.latest_run_from_work) and writes
work/output/reliability.json plus a human-readable
reliability_report.txt in the project root.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from retail_platform import reliability

PROJECT = Path(__file__).resolve().parent


def main():
    work_dir = sys.argv[1] if len(sys.argv) > 1 else PROJECT / "work"
    history = reliability.run_history(work_dir)
    report = reliability.reliability_report(history)
    out_dir = Path(work_dir) / "output"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "reliability.json").write_text(
        json.dumps(report, indent=2))
    lines = [f"Reliability report — latest run {report['latest_run']}",
             f"Runs evaluated: {report['runs']}",
             f"SLO breaches: {report['slo_breaches']}"]
    for slo in report["slos"]:
        lines.append(f"  [{slo['status']}] {slo['label']}: "
                     f"{slo['value']} (target {slo['target']})")
    if report["anomalies"]:
        lines.append(f"Anomalies: {len(report['anomalies'])}")
        for a in report["anomalies"]:
            lines.append(f"  [{a['severity']}] {a['kind']}: observed "
                         f"{a['observed']} vs median "
                         f"{a['baseline_median']} (x{a['ratio']})")
            lines.append(f"    Cause: {a['cause']}")
            lines.append(f"    Action: {a['action']}")
    else:
        lines.append("Anomalies: 0 — latest run matches its history.")
    (PROJECT / "reliability_report.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
