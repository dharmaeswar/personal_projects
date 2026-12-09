"""Tests for the Medicaid line-of-business reporting module."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from client_analytics import medicaid_reporting as mr


def test_generate_counts():
    members = mr.generate_members()
    claims = mr.generate_claims()
    assert len(members) == 121
    assert len(claims) == 301
    assert len({m["member_id"] for m in members}) == 121


def test_members_seeded_and_stable():
    first = mr.generate_members()
    second = mr.generate_members()
    assert first == second
    assert first[0]["parish"] == "East Baton Rouge"
    assert first[0]["program"] == "Medicaid Expansion"


def test_validate_members_catches_bad_enrollment():
    members = mr.generate_members()
    valid, exceptions = mr.validate_members(members)
    assert len(valid) == 120
    assert len(exceptions) == 1
    assert exceptions[0]["row_id"] == "MBR-9999"
    assert exceptions[0]["check"] == "end_before_start"


def test_validate_claims_catches_all_planted_faults():
    claims = mr.generate_claims()
    valid, exceptions = mr.validate_claims(claims)
    assert len(valid) == 298
    assert len(exceptions) == 3
    checks = {e["check"] for e in exceptions}
    assert checks == {"negative_paid_amount", "missing_service_month",
                      "duplicate_claim_id"}


def test_unpaid_claims_stay_valid_with_aging():
    claims = mr.generate_claims()
    valid, _ = mr.validate_claims(claims)
    unpaid = [c for c in valid if c["paid_amount"] is None]
    assert len(unpaid) == 4
    assert sorted(c["age_days"] for c in unpaid) == [10, 25, 45, 75]


def test_regulatory_report_reconciles_python_vs_sql():
    claims = mr.generate_claims()
    valid, _ = mr.validate_claims(claims)
    rows, mismatches = mr.regulatory_report(valid)
    assert mismatches == []
    assert len(rows) == 30  # 6 months x 5 categories
    assert sum(r["claims"] for r in rows) == 298
    assert all(r["paid_total"] > 0 for r in rows)


def test_operational_report_turnaround_and_aging():
    claims = mr.generate_claims()
    valid, _ = mr.validate_claims(claims)
    rows, aging = mr.operational_report(valid)
    assert len(rows) == 5
    assert sum(r["claims"] for r in rows) == 294  # 298 valid minus 4 unpaid
    assert all(3.0 <= r["avg_turnaround_days"] <= 45.0 for r in rows)
    buckets = {a["bucket"]: a["claims"] for a in aging}
    assert buckets == {"0-14 days": 1, "15-30 days": 1,
                       "31-60 days": 1, "60+ days": 1}


def test_ad_hoc_queries_run_with_bound_params():
    members = mr.generate_members()
    claims = mr.generate_claims()
    valid_m, _ = mr.validate_members(members)
    valid_c, _ = mr.validate_claims(claims)
    conn = mr.open_memory_db(valid_m, valid_c)
    by_cat = mr.run_ad_hoc(conn, "claims_by_category_month",
                           {"month": "2026-05"})
    assert len(by_cat) == 5
    assert sum(r[2] for r in by_cat) == 48  # 50 seeded minus 2 quarantined
    enrollment = mr.run_ad_hoc(conn, "enrollment_by_parish",
                               {"month": "2026-08"})
    assert sum(r[1] for r in enrollment) == len(
        [m for m in valid_m if m["start_month"] <= "2026-08"
         and m["end_month"] >= "2026-08"])
    top = mr.run_ad_hoc(conn, "top_members_by_paid", {"limit": 3})
    assert len(top) == 3
    assert top[0][2] >= top[1][2] >= top[2][2]
    aging = mr.run_ad_hoc(conn, "pending_claims_aging")
    assert sum(r[1] for r in aging) == 4
    conn.close()


def test_ad_hoc_unknown_query_raises():
    conn = mr.open_memory_db([], [])
    try:
        mr.run_ad_hoc(conn, "not_a_query")
    except KeyError:
        pass
    else:
        raise AssertionError("expected KeyError for unknown query")
    finally:
        conn.close()


def test_report_definitions_sql_runs():
    members = mr.generate_members()
    claims = mr.generate_claims()
    valid_m, _ = mr.validate_members(members)
    valid_c, _ = mr.validate_claims(claims)
    conn = mr.open_memory_db(valid_m, valid_c)
    failures = mr.validate_report_definitions(conn)
    assert failures == []
    conn.close()


def test_summary_names_top_category_and_slowest():
    claims = mr.generate_claims()
    valid, exceptions = mr.validate_claims(claims)
    reg_rows, mismatches = mr.regulatory_report(valid)
    op_rows, _ = mr.operational_report(valid)
    assert mismatches == []
    summary = mr.build_stakeholder_summary(reg_rows, op_rows, exceptions)
    assert "298 valid claims" in summary
    assert "3 invalid rows quarantined" in summary
    assert "Slowest category to pay" in summary


def test_summary_empty_input():
    summary = mr.build_stakeholder_summary([], [], [])
    assert "Insufficient data" in summary


def test_write_outputs(tmp_path):
    claims = mr.generate_claims()
    valid, exceptions = mr.validate_claims(claims)
    reg_rows, _ = mr.regulatory_report(valid)
    op_rows, aging = mr.operational_report(valid)
    summary = mr.build_stakeholder_summary(reg_rows, op_rows, exceptions)
    files = mr.write_outputs(str(tmp_path), reg_rows, op_rows, aging,
                             summary)
    assert files == ["medicaid_regulatory_report.csv",
                     "medicaid_operational_report.csv",
                     "medicaid_report_definitions.csv",
                     "medicaid_stakeholder_summary.txt"]
    for name in files:
        assert os.path.exists(os.path.join(str(tmp_path), name))
    with open(os.path.join(str(tmp_path),
                           "medicaid_regulatory_report.csv")) as f:
        assert len(f.readlines()) == 31  # header + 30 rows
