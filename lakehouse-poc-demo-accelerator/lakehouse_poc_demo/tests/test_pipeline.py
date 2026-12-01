"""Tests for the Lakehouse POC Demo Accelerator."""
from pathlib import Path

import pandas as pd
import pytest

from lakehouse_poc_demo import generate, governance, model
from lakehouse_poc_demo.pipeline import (
    bronze_ingest, dedupe_latest, enforce_schema, gold_aggregates,
    run_streaming, silver_clean,
)


@pytest.fixture()
def data():
    return generate.generate()


@pytest.fixture()
def lakehouse(tmp_path, data):
    out = tmp_path / "lakehouse"
    bronze_ingest(data, out)
    silver_clean(out, set(data["customers"]["customer_id"]))
    return out


def test_generate_counts_and_defects(data):
    assert len(data["customers"]) == 120
    assert len(data["orders"]) == 600 + 6 + 4 + 3
    assert len(data["clicks"]) == 2400 + 5
    defects = generate.defect_summary(data)
    assert defects["duplicate_order_ids"] == 6
    assert defects["negative_amounts"] == 4
    assert defects["unknown_customers"] == 3


def test_generate_is_seeded():
    a = generate.generate()
    b = generate.generate()
    pd.testing.assert_frame_equal(a["orders"], b["orders"])
    pd.testing.assert_frame_equal(a["clicks"], b["clicks"])


def test_schema_enforcement_rejects_missing_column(data):
    bad = data["orders"].drop(columns=["amount"])
    with pytest.raises(ValueError, match="missing columns"):
        enforce_schema(bad, {"amount": "float64"})


def test_dedupe_latest_keeps_newest():
    df = pd.DataFrame([
        {"order_id": "O1", "ingested_at": "2026-11-20T00:00:00", "amount": 10.0},
        {"order_id": "O1", "ingested_at": "2026-11-21T00:00:00", "amount": 20.0},
        {"order_id": "O2", "ingested_at": "2026-11-20T00:00:00", "amount": 5.0},
    ])
    out = dedupe_latest(df, "order_id", "ingested_at")
    assert len(out) == 2
    assert out.loc[out["order_id"] == "O1", "amount"].iloc[0] == 20.0


def test_silver_quarantines_defects(lakehouse):
    silver = pd.read_parquet(lakehouse / "silver_orders" / "data.parquet")
    quarantine = pd.read_parquet(lakehouse / "quarantine_orders" / "data.parquet")
    assert (silver["amount"] > 0).all()
    assert silver["order_id"].is_unique
    assert len(quarantine) == 4 + 3  # negative amounts + unknown customers
    assert set(quarantine["quarantine_reason"]) == {
        "non_positive_amount", "unknown_customer"}
    assert len(silver) == 600  # 600 good orders after dedupe + quarantine


def test_delta_log_records_versions(lakehouse):
    import json
    log = json.loads((lakehouse / "silver_orders" / "_delta_log.json").read_text())
    assert log[0]["version"] == 0
    assert log[0]["operation"] in ("WRITE", "MERGE")


def test_gold_reconciles_to_silver(lakehouse):
    gold = gold_aggregates(lakehouse)
    silver = pd.read_parquet(lakehouse / "silver_orders" / "data.parquet")
    assert gold["total_revenue"] == round(float(silver["amount"].sum()), 2)
    daily = pd.read_parquet(lakehouse / "gold_daily_revenue" / "data.parquet")
    assert daily["revenue"].sum() == pytest.approx(silver["amount"].sum())


def test_streaming_drops_only_late_events(tmp_path, data):
    out = tmp_path / "lakehouse"
    result = run_streaming(out, data["clicks"])
    assert result["late_events_dropped"] == 5
    assert result["events_processed"] == 2400
    sessions = pd.read_parquet(out / "gold_streaming_sessions" / "data.parquet")
    assert sessions["events"].sum() == 2400


def test_model_runs_logged(tmp_path, lakehouse):
    run_a = model.train_run(lakehouse, "test-run-a", c_value=1.0)
    run_b = model.train_run(lakehouse, "test-run-b", c_value=0.1)
    assert 0.0 <= run_a["metrics"]["accuracy"] <= 1.0
    assert 0.0 <= run_a["metrics"]["roc_auc"] <= 1.0
    assert run_a["run_name"] != run_b["run_name"]
    runs = model.list_runs(lakehouse)
    assert len(runs) == 2
    assert (lakehouse / "experiments" / "model_coefficients.json").exists()


def test_governance_masking():
    cat = governance.build_demo_catalog()
    rows = [{"customer_id": "C0001", "email": "customer0001@example.com",
             "region": "West"}]
    admin = cat.read("demo.retail.bronze_customers", rows, "admin")
    assert admin[0]["email"] == "customer0001@example.com"
    analyst = cat.read("demo.retail.bronze_customers", rows, "analyst")
    assert analyst[0]["email"] == governance.MASKED
    assert analyst[0]["region"] == "West"
    assert len(cat.lineage) == 4
    with pytest.raises(KeyError):
        cat.read("demo.retail.nope", rows, "admin")


def test_full_demo_runs(tmp_path):
    from lakehouse_poc_demo.demo import print_script, run_demo
    result = run_demo(tmp_path / "demo")
    assert result["silver"]["silver_rows"] == 600
    assert result["streaming"]["late_events_dropped"] == 5
    assert len(result["runs"]) == 2
    script = print_script(result)
    assert "LIVE DEMO SCRIPT" in script
    assert "Governance" in script
