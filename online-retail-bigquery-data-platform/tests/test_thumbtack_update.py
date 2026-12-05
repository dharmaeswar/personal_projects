"""Tests for the Dec 5, 2026 Thumbtack update: point-in-time feature
store, AI-assisted code generation workflow, and the SDLC event-contract
framework. All tests run against a fresh seeded warehouse in tmp_path.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from retail_platform import ai_workflow, feature_store, generate, ingest
from retail_platform import sdlc_framework, transforms

BASE = Path(__file__).resolve().parent.parent
AS_OF = "2026-11-15"


@pytest.fixture()
def warehouse(tmp_path):
    data = tmp_path / "data"
    generate.generate(data)
    db = tmp_path / "warehouse.db"
    conn = ingest.connect(db)
    ingest.load_bronze(conn, data)
    ingest.dedupe_orders(conn)
    ingest.dedupe_clicks(conn)
    ingest.quarantine_orders(conn)
    ingest.quarantine_clicks(conn)
    ingest.stream_clicks(conn)
    transforms.build_silver_orders(conn)
    transforms.build_silver_clicks(conn)
    transforms.build_gold(conn)
    conn.commit()
    yield conn
    conn.close()


# --- feature store ---

def test_feature_store_covers_all_customers_and_products(warehouse):
    n_c = feature_store.build_customer_features(warehouse, AS_OF)
    n_p = feature_store.build_product_features(warehouse, AS_OF)
    assert n_c == 400
    assert n_p == 150


def test_feature_store_cutoff_excludes_later_orders(warehouse):
    feature_store.build_customer_features(warehouse, AS_OF)
    later = warehouse.execute(
        "SELECT COUNT(*) FROM silver_orders WHERE order_date > ?",
        (AS_OF,)).fetchone()[0]
    assert later > 0  # the fixture really has later orders to exclude
    max_used = warehouse.execute(
        "SELECT MAX(order_date) FROM silver_orders WHERE order_date <= ?",
        (AS_OF,)).fetchone()[0]
    assert max_used <= AS_OF
    assert feature_store.check_no_leakage(warehouse, AS_OF)["leaked"] is False


def test_feature_store_serve_matches_batch(warehouse):
    feature_store.build_customer_features(warehouse, AS_OF)
    report = feature_store.check_consistency(warehouse, AS_OF)
    assert report["checked"] == 400
    assert report["mismatches"] == 0


def test_feature_store_values_are_sane(warehouse):
    feature_store.build_customer_features(warehouse, AS_OF)
    row = warehouse.execute(
        "SELECT orders_30d, orders_90d, lifetime_orders FROM "
        "fs_customer_features WHERE lifetime_orders > 0 LIMIT 1").fetchone()
    assert row is not None
    assert row[0] <= row[1] <= row[2]
    assert warehouse.execute(
        "SELECT COUNT(*) FROM fs_customer_features "
        "WHERE orders_30d < 0 OR spend_30d < 0").fetchone()[0] == 0


# --- AI workflow ---

def test_ai_workflow_approves_clean_generated_sql(warehouse):
    spec = {"intent": "daily revenue by category",
            "start_date": "2026-11-01", "end_date": "2026-11-15"}
    run = ai_workflow.run_agent_workflow(spec, warehouse)
    assert run["status"] == "approved"
    assert run["issues"] == []
    assert "agg_daily_revenue" in run["sql"]


def test_ai_workflow_rejects_unknown_intent(warehouse):
    run = ai_workflow.run_agent_workflow({"intent": "predict churn"}, warehouse)
    assert run["status"] == "needs_review"
    assert run["issues"] and "no template matches" in run["issues"][0]


def test_ai_workflow_validator_catches_star_and_bad_table(warehouse):
    issues = ai_workflow.validate_generated_sql(
        warehouse, "SELECT * FROM fct_orders")
    assert any("SELECT *" in i for i in issues)
    assert any("date/partition filter" in i for i in issues)
    issues = ai_workflow.validate_generated_sql(
        warehouse, "SELECT x FROM no_such_table WHERE order_date > '2026-11-01'")
    assert any("unknown table" in i for i in issues)


def test_ai_workflow_validator_catches_unknown_column(warehouse):
    issues = ai_workflow.validate_generated_sql(
        warehouse,
        "SELECT not_a_column FROM dim_customers WHERE lifetime_orders > 0")
    assert any("does not execute" in i for i in issues)


# --- SDLC framework ---

def test_sdlc_approves_complete_proposal():
    proposal = {
        "name": "return_initiated",
        "fields": {"event_id": "string", "event_ts": "timestamp",
                   "order_id": "string", "reason": "string",
                   "customer_email": "string"},
        "owner": "embedded-data-eng",
        "retention_days": 365,
        "pii_fields": ["customer_email"],
        "pii_handling": {"customer_email": "hash before warehouse load"},
        "description": "Customer starts a return for an order.",
    }
    review = sdlc_framework.review_new_event(proposal)
    assert review["approved"] is True
    assert review["findings"] == []


def test_sdlc_blocks_proposal_with_gaps():
    review = sdlc_framework.review_new_event({
        "name": "ReturnInitiated",
        "fields": {"order_id": "string", "customer_email": "string"},
        "pii_fields": ["customer_email"],
    })
    assert review["approved"] is False
    text = " ".join(review["findings"])
    assert "snake_case" in text
    assert "missing required base field: event_id" in text
    assert "no owner named" in text
    assert "no retention window set" in text
    assert "no handling declared" in text
    assert "no description" in text


def test_sdlc_blocks_duplicate_event_name():
    review = sdlc_framework.review_new_event({
        "name": "click",
        "fields": {"event_id": "string", "event_ts": "timestamp"},
        "owner": "embedded-data-eng", "retention_days": 90,
        "description": "A duplicate of the existing click event.",
    })
    assert review["approved"] is False
    assert any("already exists" in f for f in review["findings"])
