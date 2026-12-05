"""Gold marts: reconciliation, defect rate, RAG features."""
from __future__ import annotations

from title_lakehouse.delta import DeltaTable


def test_gold_reconciles_to_silver(run):
    g = run["summary"]["gold"]
    assert g["reconciliation_diff"] == 0.0
    assert g["daily_closing_volume_total_loan"] == g["silver_current_total_loan"]


def test_defect_rate_matches(run):
    g = run["summary"]["gold"]
    assert 0.0 <= g["overall_defect_rate"] <= 1.0
    assert g["title_defect_rate_rows"] > 0
    defects = DeltaTable(run["out"] / "gold" / "title_defect_rate").read()
    assert abs(defects["defects"].sum() / defects["orders"].sum()
               - g["overall_defect_rate"]) < 0.01


def test_rag_features_shape(run):
    g = run["summary"]["gold"]
    assert g["rag_features_rows"] == run["summary"]["silver"]["dim_title_order_current_rows"]
    rag = DeltaTable(run["out"] / "gold" / "rag_features").read()
    assert len(rag) == run["summary"]["silver"]["dim_title_order_current_rows"]
    assert rag["features"].map(len).eq(g["rag_feature_width"]).all()
    assert rag["features"].map(sum).gt(0).all()


def test_escrow_aging(run):
    g = run["summary"]["gold"]
    assert g["escrow_aging_rows"] > 0
    aging = DeltaTable(run["out"] / "gold" / "escrow_aging").read()
    assert set(aging["age_bucket"]) <= {"0-1 days", "2-3 days", "4+ days"}
    assert aging["escrows"].sum() == run["summary"]["silver"]["fact_escrow_rows"]
