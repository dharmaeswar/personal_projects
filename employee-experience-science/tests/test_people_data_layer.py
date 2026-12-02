"""Tests for the People data layer (canonical models, metrics, DQ checks)."""

from experience_science.people_data_layer import (
    build_layer, compute_metrics, run_quality_checks,
    dashboard_aggregates, generate_sources, METRIC_DEFINITIONS)


def test_sources_are_deterministic():
    a = generate_sources()
    b = generate_sources()
    assert a == b
    assert len(a["raw_employees"]) > 400
    assert len(a["raw_requisitions"]) == 60
    assert len(a["raw_applications"]) > 400
    assert len(a["raw_offers"]) > 0
    assert len(a["raw_hires"]) > 0


def test_layer_builds_and_models_exist():
    conn, summary = build_layer()
    tables = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    for expected in ("stg_workday_employees", "dim_employee",
                     "fct_headcount_monthly", "fct_attrition_monthly",
                     "fct_hiring_funnel", "mart_people_metrics"):
        assert expected in tables
    assert summary["months"] == 23


def test_headcount_reconciles_with_roster():
    conn, _ = build_layer()
    # Headcount in the last month, recomputed in Python from the roster.
    rows = conn.execute(
        "SELECT hire_date, termination_date FROM dim_employee").fetchall()
    expected = sum(
        1 for r in rows
        if r[0] <= "2026-11-30"
        and (r[1] is None or r[1] > "2026-11-30"))
    got = conn.execute(
        "SELECT SUM(headcount) FROM fct_headcount_monthly "
        "WHERE month = '2026-11'").fetchone()[0]
    assert got == expected
    assert expected > 350


def test_attrition_rate_is_a_rate():
    conn, _ = build_layer()
    metrics = compute_metrics(conn)
    for m in metrics["monthly"]:
        assert 0.0 <= m["attrition_rate"] <= 1.0
        assert m["headcount"] >= 0
        assert m["terminations"] >= 0
    # At least one month has terminations and one has hires.
    assert any(m["terminations"] > 0 for m in metrics["monthly"])
    assert any(m["hires"] > 0 for m in metrics["monthly"])


def test_funnel_rates_are_bounded():
    conn, _ = build_layer()
    metrics = compute_metrics(conn)
    assert 0.0 <= metrics["time_to_fill_days"] <= 90.0
    assert 0.0 < metrics["time_to_hire_days"] <= 120.0
    assert metrics["applications_per_requisition"] >= 8.0
    for m in metrics["monthly"]:
        rate = m["offer_accept_rate"]
        assert rate is None or 0.0 <= rate <= 1.0


def test_metric_definitions_cover_every_metric():
    for key in ("headcount", "attrition_rate", "offer_accept_rate",
                "time_to_fill_days", "time_to_hire_days",
                "applications_per_requisition"):
        assert key in METRIC_DEFINITIONS
        assert len(METRIC_DEFINITIONS[key]) > 20


def test_quality_checks_pass_on_clean_data():
    conn, _ = build_layer()
    checks = run_quality_checks(conn)
    assert len(checks) == 10
    failed = [c for c in checks if not c["passed"]]
    assert failed == []


def test_quality_checks_catch_bad_rows():
    sources = generate_sources()
    # Duplicate employee, orphan application, termination before hire,
    # null hire date, future hire date.
    bad = dict(sources["raw_employees"][0])
    sources["raw_employees"].append(dict(bad))
    sources["raw_employees"].append({
        "employee_id": "E99998", "hire_date": None,
        "termination_date": None, "termination_type": None,
        "org": "Tech", "job_family": "Engineering",
        "location": "Remote", "manager_id": None})
    sources["raw_employees"].append({
        "employee_id": "E99997", "hire_date": "2026-01-01",
        "termination_date": "2025-06-01", "termination_type": "voluntary",
        "org": "Tech", "job_family": "Engineering",
        "location": "Remote", "manager_id": None})
    sources["raw_employees"].append({
        "employee_id": "E99996", "hire_date": "2027-03-01",
        "termination_date": None, "termination_type": None,
        "org": "Tech", "job_family": "Engineering",
        "location": "Remote", "manager_id": None})
    sources["raw_applications"].append({
        "app_id": "APP-ORPHAN-01", "req_id": "REQ-XXXX",
        "applied_date": "2026-02-01", "source": "job board"})
    conn, _ = build_layer(sources)
    checks = {c["name"]: c for c in run_quality_checks(conn)}
    assert not checks["employee_id unique"]["passed"]
    assert not checks["hire_date present"]["passed"]
    assert not checks["no future hire dates"]["passed"]
    assert not checks["termination after hire"]["passed"]
    assert not checks["applications reference a requisition"]["passed"]
    # The clean checks still pass.
    assert checks["offers reference an application"]["passed"]
    assert checks["hires reference an employee"]["passed"]


def test_dashboard_aggregates_reconcile():
    conn, _ = build_layer()
    agg = dashboard_aggregates(conn)
    assert set(agg) == {"headcount_by_org_month", "attrition_by_org_month",
                        "hiring_funnel_month"}
    # Monthly headcount by org sums to the mart headcount.
    mart = {m["month"]: m["headcount"] for m in
            compute_metrics(conn)["monthly"]}
    totals = {}
    for row in agg["headcount_by_org_month"]:
        totals[row["month"]] = totals.get(row["month"], 0) + row["headcount"]
    assert totals == mart
    # Funnel applications sum to the staged total.
    staged = conn.execute(
        "SELECT COUNT(*) FROM stg_greenhouse_applications").fetchone()[0]
    assert sum(r["applications"] for r in agg["hiring_funnel_month"]) == staged
