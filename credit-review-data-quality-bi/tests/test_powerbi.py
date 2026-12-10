from credit_review_bi import build_dataset, run_quality_checks
from credit_review_bi.powerbi import (
    DAX_MEASURES, WAREHOUSE_SQL, build_star_schema, clean_rows,
    refresh_gate, to_csv,
)


def test_quarantine_names_planted_defects():
    loans, findings, quarantined = clean_rows(build_dataset())
    ids = {row_id for row_id, _ in quarantined}
    assert "LN-9999" in ids and "FD-9999" in ids
    assert len({l["loan_id"] for l in loans}) == len(loans)
    assert all(l["outstanding"] >= 0 and l["risk_rating"] for l in loans)


def test_star_schema_fact_reconciles_to_clean_loans():
    dataset = build_dataset()
    tables, _ = build_star_schema(dataset)
    loans, _, _ = clean_rows(dataset)
    fact_loans = {r["loan_id"] for r in tables["fact_loan_review"]}
    assert fact_loans == {l["loan_id"] for l in loans}
    assert {d["segment_key"] for d in tables["dim_segment"]} == \
        {r["segment_key"] for r in tables["fact_loan_review"]}


def test_dax_catalogue_and_sql_cover_dashboard_measures():
    names = {m["measure"] for m in DAX_MEASURES}
    assert {"Total Outstanding", "Open Findings",
            "Data Quality Score"} <= names
    assert all(m["dax"] and m["definition"] for m in DAX_MEASURES)
    assert "fact_loan_review" in WAREHOUSE_SQL
    assert "LEFT JOIN findings" in WAREHOUSE_SQL


def test_refresh_gate_reports_quarantine_and_failed_checks():
    dataset = build_dataset()
    gate = refresh_gate(dataset, run_quality_checks(dataset))
    assert gate["publish_clean_subset"] is True
    assert gate["quarantined_rows"] >= 3
    assert gate["checks_passed"] + len(gate["failed_checks"]) == gate["checks_run"]


def test_csv_export_has_header_and_rows():
    tables, _ = build_star_schema(build_dataset())
    text = to_csv(tables["dim_segment"])
    assert text.splitlines()[0] == "segment_key,segment"
    assert len(text.splitlines()) == 1 + len(tables["dim_segment"])
