"""Run the full Tableau KPI dashboard delivery pipeline.

Steps: generate synthetic data -> load into SQLite -> quarantine bad
claims -> reconcile Python vs SQL totals -> compute KPIs with complex
SQL -> build and validate the Tableau workbook spec -> publish to the
simulated Tableau Server (permission groups + extract refresh) ->
export self-service CSVs, HTML dashboard and stakeholder summary.
Exits non-zero on any reconciliation mismatch, workbook error or
publish failure.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from tableau_delivery import kpi, seed, self_service, server, triggers, workbook

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE, "claims_mart.db")
OUT_DIR = os.path.join(BASE, "dashboards")


def main():
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    conn = seed.open_db(DB_PATH)
    seed.load(conn, seed.generate())

    bad = kpi.validate_claims(conn)
    mismatches = kpi.reconcile_python_vs_sql(conn)
    if mismatches:
        print("RECONCILIATION FAILED:", file=sys.stderr)
        for m in mismatches:
            print(" ", m, file=sys.stderr)
        return 1

    by_product = kpi.kpi_by_product(conn)
    by_channel = kpi.kpi_by_channel(conn)
    trend = kpi.pmpm_trend(conn)
    variance = kpi.variance_vs_target(conn)

    # Stella-style member trigger report: ranked outreach list for
    # clinical intervention, outreach and navigation support.
    trigger_scores, trigger_sum = triggers.trigger_report(conn)

    spec = workbook.build_workbook(by_product, by_channel, trend)
    errors = workbook.validate_workbook(spec)
    if errors:
        print("WORKBOOK INVALID:", file=sys.stderr)
        for e in errors:
            print(" ", e, file=sys.stderr)
        return 1

    receipt = server.publish(
        spec, site="Cigna Analytics", project="Product Performance",
        permissions=[{"group": "Product Leadership", "role": "Viewer"},
                     {"group": "Analytics Team", "role": "Editor"},
                     {"group": "BI Admins", "role": "Admin"}],
        refresh={"interval": "daily", "time": "06:00"})

    written = self_service.export_csvs({
        "kpi_by_product": by_product,
        "kpi_by_channel": by_channel,
        "pmpm_trend": trend,
        "variance_vs_target": variance,
        "trigger_report": trigger_scores,
    }, OUT_DIR)
    html = self_service.render_dashboard_html({
        "KPI by Product Line": by_product,
        "KPI by Channel": by_channel,
        "PMPM Trend": trend,
    }, os.path.join(OUT_DIR, "dashboard.html"))
    summary = self_service.stakeholder_summary(
        by_product, by_channel, trend, variance,
        os.path.join(OUT_DIR, "summary.txt"))
    with open(os.path.join(OUT_DIR, "workbook.json"), "w") as f:
        json.dump(spec, f, indent=2)
    with open(os.path.join(OUT_DIR, "publish_receipt.json"), "w") as f:
        json.dump(receipt, f, indent=2)

    print(f"Claims quarantined: {len(bad)} "
          f"({', '.join(r for _, r in bad)})")
    print(f"Trigger report: {trigger_sum['members_scored']} members scored, "
          f"{trigger_sum['high_priority']} High / "
          f"{trigger_sum['medium_priority']} Medium / "
          f"{trigger_sum['low_priority']} Low; High-priority paid "
          f"${trigger_sum['high_priority_paid']:,.2f}, modelled savings "
          f"(10%) ${trigger_sum['modelled_savings_10pct']:,.2f}")
    print(f"Workbook '{spec['workbook']}': {len(spec['sheets'])} sheets, "
          f"{len(spec['dashboards'])} dashboards, 0 validation errors")
    print(f"Published to {receipt['site']} / {receipt['project']}: "
          f"workbook {receipt['workbook_id']}, "
          f"{len(receipt['permissions'])} permission groups, "
          f"{receipt['refresh']['interval']} refresh at "
          f"{receipt['refresh']['time']}")
    print(f"Self-service exports: {len(written)} CSVs + HTML dashboard")
    print(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
