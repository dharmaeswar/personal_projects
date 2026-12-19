from spark_pipeline.dataops_cdc import CdcStore, micro_batches, run_stream

E = lambda aid, seq, op="U", amt=100.0: {"account_id": aid, "seq": seq, "op": op,
                                         "amount": amt, "event_ts": "2026-12-19T00:00:00Z"}

def test_upsert_latest_wins():
    s = CdcStore().apply([E("a", 1, "I", 10), E("a", 2, "U", 20)])
    assert s.snapshot()[0]["amount"] == 20 and s.applied == 2

def test_stale_out_of_order_skipped():
    s = CdcStore().apply([E("a", 5, "U", 50), E("a", 3, "U", 30)])
    assert s.snapshot()[0]["amount"] == 50 and s.skipped_stale == 1

def test_delete_removes():
    s = CdcStore().apply([E("a", 1, "I"), E("a", 2, "D", 0)])
    assert s.snapshot() == []

def test_contract_quarantine():
    s = CdcStore().apply([{"account_id": "a"}, E("b", 1, "X")])
    assert len(s.quarantined) == 2 and s.applied == 0

def test_idempotent_replay():
    ev = [E("a", 1, "I", 10), E("b", 1, "I", 20)]
    s = CdcStore().apply(ev).apply(ev)
    assert len(s.snapshot()) == 2 and s.skipped_stale == 2

def test_quality_gate_and_verdict():
    s = run_stream([E(str(i), 1, "I") for i in range(20)], size=5)
    assert s.quality_gate()["passed"] and s.promotion_verdict() == "PROMOTE"

def test_gate_holds_on_bad_data():
    s = CdcStore().apply([{"bad": 1}] * 5 + [E("a", 1, "I")])
    assert s.promotion_verdict() == "HOLD"

def test_micro_batches():
    assert [len(b) for b in micro_batches(list(range(7)), 3)] == [3, 3, 1]
