"""Governance (PII, lineage, catalog) and the semantic layer."""

from src import contracts, governance, semantic


def test_no_pii_in_marts(conn, schema):
    results = governance.check_pii(
        conn, schema, contracts.pii_columns(schema))
    assert len(results) == 3  # one per mart
    assert all(r["status"] == "PASS" for r in results)


def test_pii_columns_declared(schema):
    pii = contracts.pii_columns(schema)
    assert pii == {"holders": ["full_name", "dob", "ssn_last4"]}


def test_lineage_covers_all_models():
    from pathlib import Path
    lineage = governance.build_lineage(
        Path(__file__).resolve().parent.parent)
    assert set(lineage) == {"stg_policies", "stg_premiums", "stg_claims",
                            "int_policy_monthly", "mart_persistency",
                            "mart_claims_experience", "mart_agent_production"}
    assert "stg_policies" in lineage["mart_persistency"]
    assert "int_policy_monthly" in lineage["mart_claims_experience"]
    assert "src_policies" in lineage["stg_policies"]


def test_semantic_metrics_evaluate(conn):
    from pathlib import Path
    metrics = semantic.load_metrics(Path(__file__).resolve().parent.parent)
    assert len(metrics) == 5
    results = semantic.validate_metrics(conn, metrics)
    assert all(r["status"] == "PASS" for r in results)
    by_name = {r["metric"]: r["value"] for r in results}
    assert 0 < by_name["persistency_rate"] <= 1
    assert 0 < by_name["claims_ratio"] <= 1
    assert by_name["premium_in_force"] > 0
    assert by_name["policies_in_force"] > 0
    assert by_name["avg_claim_amount"] > 0
