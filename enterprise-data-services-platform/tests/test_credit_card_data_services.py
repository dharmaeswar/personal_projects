import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from enterprise_data_services.credit_card_data_services import (
    decisioning_features, elt_microbatch, mask_pii, ods_account_summary,
    pipeline_report, serve, validate_record,
)

ROWS = [
    {"account_id": "A1", "customer_id": "C1", "event_ts": "2026-12-01T10:00:00", "amount": 50.0, "channel": "pos"},
    {"account_id": "A1", "customer_id": "C1", "event_ts": "2026-12-01T11:00:00", "amount": 150.0, "channel": "ecommerce"},
    {"account_id": "A2", "customer_id": "C2", "event_ts": "2026-12-01T12:00:00", "amount": 20.0, "channel": "atm"},
]


def test_validate_ok():
    assert validate_record(ROWS[0]) == []


def test_validate_missing_and_invalid():
    errors = validate_record({"account_id": "A9", "amount": -5, "channel": "phone"})
    assert "missing:customer_id" in errors
    assert "invalid:amount" in errors
    assert "invalid:channel" in errors


def test_mask_pii_stable_and_hidden():
    assert mask_pii("C1") == mask_pii("C1")
    assert "C1" not in mask_pii("C1")


def test_elt_quarantines_bad_and_duplicate():
    result = elt_microbatch(ROWS + [ROWS[0], {"account_id": "AX"}])
    assert len(result["landed"]) == 3
    assert len(result["quarantine"]) == 2


def test_elt_masks_customer():
    result = elt_microbatch(ROWS)
    assert all(r["customer_id"].startswith("cust_") for r in result["landed"])


def test_ods_summary_totals():
    summary = ods_account_summary(elt_microbatch(ROWS)["landed"])
    a1 = next(s for s in summary if s["account_id"] == "A1")
    assert a1["txn_count"] == 2 and a1["total_amount"] == 200.0
    assert a1["channels"] == ["ecommerce", "pos"]


def test_decisioning_features():
    feats = decisioning_features(elt_microbatch(ROWS)["landed"])
    a1 = next(f for f in feats if f["account_id"] == "A1")
    assert a1["avg_amount"] == 100.0 and a1["ecommerce_share"] == 0.5


def test_serve_account_summary():
    out = serve("account_summary", "v1", elt_microbatch(ROWS)["landed"])
    assert out["ok"] and len(out["data"]) == 2


def test_serve_rejects_bad_version_and_contract():
    landed = elt_microbatch(ROWS)["landed"]
    assert serve("account_summary", "v9", landed)["error"] == "unsupported_version"
    assert serve("nope", "v1", landed)["error"] == "unknown_contract"


def test_pipeline_report_counts():
    report = pipeline_report(ROWS + [{"account_id": "AX"}])
    assert report == {"input_rows": 4, "landed_rows": 3, "quarantined_rows": 1,
                      "accounts": 2, "contract_version": "v1"}
