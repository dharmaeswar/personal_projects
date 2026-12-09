"""Run the full client-analytics pipeline and print the summary.

Steps: generate synthetic data -> load into SQLite -> validate/QA ->
reconcile Python vs SQL aggregates -> compute KPIs and trends ->
write dashboard CSVs + HTML -> print the stakeholder summary.
Exits non-zero if any reconciliation mismatch is found.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from client_analytics import (analysis, bi_measures, brief, dashboard, dashboard_qa,
                            data, ingest, medicaid_reporting, report,
                            service_kpis, validate)

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE, "client_analytics.db")
OUT_DIR = os.path.join(BASE, "dashboards")


def main():
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    conn = ingest.open_db(DB_PATH)
    dataset = data.generate()
    ingest.load(conn, dataset)

    valid, txn_exceptions = validate.validate_transactions(conn)
    acct_exceptions = validate.validate_accounts(conn)
    exceptions = txn_exceptions + acct_exceptions
    mismatches = validate.reconcile_python_vs_sql(conn, valid)
    if mismatches:
        print(f"RECONCILIATION FAILED: {len(mismatches)} mismatches", file=sys.stderr)
        for m in mismatches:
            print(" ", m, file=sys.stderr)
        return 1

    monthly = analysis.month_over_month(analysis.kpi_by_month(valid))
    channels = analysis.kpi_by_channel(valid)
    top = analysis.top_clients(conn, valid)
    ops = analysis.ops_summary(conn)
    measures = bi_measures.compute_measures(monthly, channels)
    measure_mismatches = bi_measures.validate_measures_against_sql(conn, measures)
    if measure_mismatches:
        print(f"MEASURE CHECK FAILED: {len(measure_mismatches)} mismatches",
              file=sys.stderr)
        for m in measure_mismatches:
            print(" ", m, file=sys.stderr)
        return 1
    files = dashboard.build(OUT_DIR, monthly, channels, top, ops,
                            exceptions, mismatches)
    qa = dashboard_qa.run_qa(conn, monthly, channels)
    qa_path = dashboard_qa.write_qa_report(
        os.path.join(OUT_DIR, "dashboard_qa_report.txt"), qa)
    spec_path = dashboard_qa.write_spec_csv(
        os.path.join(OUT_DIR, "dashboard_spec.csv"))
    if not qa["checks_passed"]:
        print(f"DASHBOARD QA FAILED: {len(qa['issues'])} issues", file=sys.stderr)
        for i in qa["issues"]:
            print(" ", i, file=sys.stderr)
        return 1
    star_files = bi_measures.export_star_schema(
        conn, valid, os.path.join(OUT_DIR, "star_schema"))
    measure_files = bi_measures.write_measures_csv(measures, OUT_DIR)
    summary = report.build(monthly, channels, top, ops,
                           len(valid), len(dataset["transactions"]),
                           exceptions, mismatches)
    with open(os.path.join(OUT_DIR, "summary.txt"), "w") as f:
        f.write(summary)
    account_client = {r["account_id"]: r["client_id"]
                      for r in conn.execute("SELECT account_id, client_id FROM accounts")}
    segments = {r["client_id"]: r["segment"]
                for r in conn.execute("SELECT client_id, segment FROM clients")}
    briefs = brief.build_briefs(valid, account_client, segments, ops)
    brief_files = brief.write_briefs(os.path.join(OUT_DIR, "briefs"), briefs)
    svc_orders = service_kpis.generate_orders()
    svc_valid, svc_exceptions = service_kpis.validate_orders(svc_orders)
    svc_overall = service_kpis.kpi_overall(svc_valid)
    svc_by_cat = service_kpis.kpi_by_category(svc_valid)
    svc_summary = service_kpis.build_executive_summary(
        svc_overall, svc_by_cat, svc_exceptions)
    svc_files = service_kpis.write_outputs(OUT_DIR, svc_by_cat, svc_summary)
    med_members = medicaid_reporting.generate_members()
    med_claims = medicaid_reporting.generate_claims()
    med_valid_m, med_m_exceptions = medicaid_reporting.validate_members(
        med_members)
    med_valid_c, med_c_exceptions = medicaid_reporting.validate_claims(
        med_claims)
    med_exceptions = med_m_exceptions + med_c_exceptions
    med_reg, med_mismatches = medicaid_reporting.regulatory_report(
        med_valid_c)
    if med_mismatches:
        print(f"MEDICAID RECONCILIATION FAILED: {len(med_mismatches)} "
              f"mismatches", file=sys.stderr)
        for m in med_mismatches:
            print(" ", m, file=sys.stderr)
        return 1
    med_op, med_aging = medicaid_reporting.operational_report(med_valid_c)
    med_conn = medicaid_reporting.open_memory_db(med_valid_m, med_valid_c)
    med_def_failures = medicaid_reporting.validate_report_definitions(
        med_conn)
    med_conn.close()
    if med_def_failures:
        print(f"MEDICAID REPORT DEFINITIONS FAILED: "
              f"{len(med_def_failures)} failures", file=sys.stderr)
        for m in med_def_failures:
            print(" ", m, file=sys.stderr)
        return 1
    med_summary = medicaid_reporting.build_stakeholder_summary(
        med_reg, med_op, med_exceptions)
    med_files = medicaid_reporting.write_outputs(
        OUT_DIR, med_reg, med_op, med_aging, med_summary)
    print(summary)
    print(f"Dashboard QA: {'PASS' if qa['checks_passed'] else 'FAIL'}; "
          f"report: {qa_path}; spec: {spec_path}; "
          f"query timings: {', '.join(t['query'] + '=' + str(t['seconds']) + 's' for t in qa['query_timings'])}; "
          f"performance findings: {len(qa['performance_findings'])}.")
    print(f"Dashboard files written to {OUT_DIR}: {', '.join(files)}")
    print(f"Star schema files: {', '.join(star_files)}; "
          f"measure files: {', '.join(measure_files)}")
    print(f"Total valid volume: ${measures['total_volume']:,.2f}; "
          f"measure check vs SQL: {len(measure_mismatches)} mismatches.")
    print(f"Business-question briefs written: {', '.join(brief_files)}.")
    print(f"Service spares KPIs: {len(svc_valid)} valid orders, "
          f"{len(svc_exceptions)} exceptions; fill rate "
          f"{svc_overall['fill_rate_pct']:.2f}%, on-time "
          f"{svc_overall['on_time_pct']:.2f}%; files: "
          f"{', '.join(svc_files)}.")
    print(f"Medicaid LOB reporting: {len(med_valid_c)} valid claims, "
          f"{len(med_valid_m)} valid members, "
          f"{len(med_exceptions)} exceptions; "
          f"${sum(r['paid_total'] for r in med_reg):,.2f} paid; "
          f"files: {', '.join(med_files)}.")
    print(f"Exceptions queued: {len(exceptions)} "
          f"({len(txn_exceptions)} transaction, {len(acct_exceptions)} account).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
