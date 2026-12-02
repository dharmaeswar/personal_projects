"""Build the People data layer and write the report + dashboard JSON."""

from experience_science.people_data_layer import (
    build_layer, compute_metrics, run_quality_checks, build_report,
    dashboard_aggregates)
import json


def main():
    conn, summary = build_layer()
    metrics = compute_metrics(conn)
    checks = run_quality_checks(conn)
    report = build_report(conn, summary, metrics, checks)
    with open("people_data_layer_report.txt", "w") as f:
        f.write(report)
    with open("people_dashboard.json", "w") as f:
        json.dump(dashboard_aggregates(conn), f, indent=2)
    print(report)


if __name__ == "__main__":
    main()
