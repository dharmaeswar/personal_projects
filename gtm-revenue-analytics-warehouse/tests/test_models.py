"""Model tests: dbt-style ref resolution, run order, mart fidelity."""
from gtm_analytics.models import MODEL_ORDER, resolve_refs, run_models


def test_ref_resolution():
    assert resolve_refs("SELECT * FROM {{ ref('dim_opportunity') }}") == \
        "SELECT * FROM dim_opportunity"
    assert resolve_refs("SELECT 1") == "SELECT 1"


def test_model_order_declared():
    assert MODEL_ORDER[0] == "int_opportunity_enriched"
    assert MODEL_ORDER[1:] == ["mart_pipeline", "mart_revenue", "mart_product_usage"]


def test_mart_pipeline_matches_fact(conn):
    by_stage = dict(conn.execute(
        "SELECT stage, total_amount_usd FROM mart_pipeline").fetchall())
    # Negotiation 120k, Proposal 85k+96k, Qualification 150k, Prospecting 38k,
    # Closed Won 240k+480k, Closed Lost 42k
    assert by_stage == {"Negotiation": 120000.0, "Proposal": 181000.0,
                        "Qualification": 150000.0, "Prospecting": 38000.0,
                        "Closed Won": 720000.0, "Closed Lost": 42000.0}


def test_mart_revenue_matches_fact(conn):
    rows = dict(conn.execute(
        "SELECT period, total_amount_usd FROM mart_revenue").fetchall())
    assert rows == {"2026-10": 60000.0, "2026-11": 67083.33}


def test_mart_product_usage_matches_fact(conn):
    rows = conn.execute(
        "SELECT account_id, SUM(total_tokens) FROM mart_product_usage GROUP BY account_id"
    ).fetchall()
    assert dict(rows) == {"ACC-1001": 2650000, "ACC-1003": 3170000,
                          "ACC-1002": 410000, "ACC-1005": 680000}


def test_rerun_models_refreshes_marts(conn):
    results = run_models(conn)
    assert results["mart_pipeline"] == 6
    assert results["mart_revenue"] == 2
    assert results["mart_product_usage"] == 5
    # Intermediate rebuilt, not duplicated.
    assert conn.execute("SELECT COUNT(*) FROM int_opportunity_enriched").fetchone()[0] == 8
