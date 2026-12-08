"""Tests for the AI-ready payment data platform (Amex Req 26013159)."""
import os
import sqlite3

import pytest

from data_platform.ai_payments import (
    EVAL_QUESTIONS,
    PaymentEvent,
    VectorIndex,
    build_feature_marts,
    evaluate_retrieval,
    governance_report,
    governance_scan,
    ingest_events,
    run_demo,
    seed_events,
    validate_event,
)


def _event(**overrides):
    base = dict(auth_id="AUTH-1", card_id="CARD-0001",
                merchant_category="retail", amount=50.0, currency="USD",
                channel="in-store", country="US",
                event_time="2026-11-30T12:00:00+00:00", risk_score=0.2)
    base.update(overrides)
    return PaymentEvent(**base)


def test_seed_count_and_faults():
    events = seed_events()
    assert len(events) == 200
    valid, quarantine = ingest_events(events)
    assert len(valid) == 196
    assert len(quarantine) == 4


def test_quarantine_reasons_cover_all_four_faults():
    _, quarantine = ingest_events(seed_events())
    reasons = {err for row in quarantine for err in row["errors"]}
    assert any("non-positive amount" in r for r in reasons)
    assert any("missing card_id" in r for r in reasons)
    assert any("duplicate auth_id" in r for r in reasons)
    assert any("in the future" in r for r in reasons)


def test_duplicate_auth_id_detected():
    event = _event(auth_id="AUTH-9")
    errors = validate_event(event, ["AUTH-9"])
    assert any("duplicate" in e for e in errors)


def test_valid_event_has_no_errors():
    assert validate_event(_event(), []) == []


def test_negative_amount_rejected():
    assert validate_event(_event(amount=-1.0), []) != []


def test_future_event_rejected():
    errors = validate_event(
        _event(event_time="2026-12-02T12:00:00+00:00"), [])
    assert any("future" in e for e in errors)


def test_unknown_category_and_currency_rejected():
    assert validate_event(_event(merchant_category="yachts"), []) != []
    assert validate_event(_event(currency="XXX"), []) != []


def test_feature_marts_row_counts(tmp_path):
    valid, _ = ingest_events(seed_events())
    db_path = str(tmp_path / "features.db")
    counts = build_feature_marts(valid, db_path)
    assert counts["fact_rows"] == 196
    assert counts["feature_rows"] == counts["cards"]
    assert counts["cards"] > 1


def test_feature_rows_carry_explainability(tmp_path):
    valid, _ = ingest_events(seed_events())
    db_path = str(tmp_path / "features.db")
    build_feature_marts(valid, db_path)
    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute(
            "SELECT txn_count, source_event_count, transform_version "
            "FROM card_features_24h LIMIT 1").fetchone()
    finally:
        conn.close()
    assert row is not None
    assert row[0] == row[1]  # txn count equals the traced source event count
    assert row[2] == "ai-payments-v1"


def test_feature_math_on_hand_built_rows(tmp_path):
    events = [
        _event(auth_id="A1", card_id="CARD-1", amount=100.0, country="US"),
        _event(auth_id="A2", card_id="CARD-1", amount=50.0, country="GB"),
        _event(auth_id="A3", card_id="CARD-1", amount=150.0, country="US"),
    ]
    db_path = str(tmp_path / "features.db")
    build_feature_marts(events, db_path)
    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute(
            "SELECT txn_count, total_spend, avg_amount, "
            "distinct_categories, cross_border_share, max_amount "
            "FROM card_features_24h WHERE card_id='CARD-1'").fetchone()
    finally:
        conn.close()
    assert row == (3, 300.0, 100.0, 1, round(1 / 3, 4), 150.0)


def test_retrieval_returns_top_k_ranked():
    index = VectorIndex()
    results = index.retrieve("how do merchants avoid storing card numbers", k=3)
    assert len(results) == 3
    assert results[0][0] == "tokenization"
    scores = [score for _, score in results]
    assert scores == sorted(scores, reverse=True)


def test_retrieval_eval_reports_recall_and_mrr():
    result = evaluate_retrieval()
    assert result["questions"] == len(EVAL_QUESTIONS)
    assert 0.0 <= result["recall_at_k"] <= 1.0
    assert 0.0 <= result["mrr"] <= 1.0
    assert result["recall_at_k"] >= 0.5


def test_governance_scan_flags_pan_and_masks_it():
    findings = governance_scan([
        "auth AUTH-1 card CARD-0001 approved",
        "auth AUTH-2 card 4111111111111111 approved",
    ])
    assert len(findings) == 1
    assert findings[0]["finding"] == "possible unmasked PAN"
    assert "4111111111111111" not in findings[0]["masked"]
    assert "<PAN-REDACTED>" in findings[0]["masked"]


def test_governance_scan_clean_payloads_pass():
    assert governance_scan(["auth AUTH-1 card CARD-0001 approved"]) == []


def test_governance_report_counts(tmp_path):
    valid, quarantine = ingest_events(seed_events())
    eval_result = evaluate_retrieval()
    report = governance_report(len(valid), quarantine, eval_result, [])
    assert report["events_valid"] == 196
    assert report["events_quarantined"] == 4
    assert report["pan_findings"] == 0
    assert report["retrieval_recall_at_k"] == eval_result["recall_at_k"]
    assert "source_event_count" in report["explainability"]


def test_demo_end_to_end_writes_artifacts(tmp_path):
    out = str(tmp_path / "ai_payments_outputs")
    result = run_demo(output_dir=out)
    assert result["events_seeded"] == 200
    assert result["events_valid"] == 196
    assert result["events_quarantined"] == 4
    assert result["marts"]["fact_rows"] == 196
    assert result["governance"]["pan_findings"] == 1
    assert os.path.exists(os.path.join(out, "summary.txt"))
    assert os.path.exists(os.path.join(out, "lineage.json"))
    assert os.path.exists(os.path.join(out, "features.db"))
