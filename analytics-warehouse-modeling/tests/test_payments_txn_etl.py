import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from payments_txn_etl import validate, load_mart, reconcile, runbook

ROWS = [
 {"txn_id":"t1","merchant_id":"m1","amount_cents":1000,"currency":"USD","status":"approved","txn_date":"2026-12-27"},
 {"txn_id":"t2","merchant_id":"m1","amount_cents":2000,"currency":"USD","status":"declined","txn_date":"2026-12-27"},
 {"txn_id":"t1","merchant_id":"m1","amount_cents":1000,"currency":"USD","status":"approved","txn_date":"2026-12-27"},
 {"txn_id":"t3","merchant_id":"","amount_cents":-5,"currency":"USD","status":"bogus","txn_date":"2026-12-27"},
]
def test_validate_quarantines():
    clean, q = validate(ROWS); assert len(clean)==2 and len(q)==2
    assert any("duplicate:txn_id" in r["reasons"] for r in q)
def test_mart_idempotent_and_daily():
    clean,_ = validate(ROWS); mart, daily = load_mart(clean+clean)
    assert len(mart)==2 and daily[("2026-12-27","USD")]["approved_cents"]==1000
def test_reconcile():
    clean,_ = validate(ROWS); mart,_ = load_mart(clean)
    rec = reconcile(ROWS, mart); assert rec["approval_rate"]==0.5 and "t3" in rec["missing_in_mart"]
def test_runbook():
    assert len(runbook())==6
