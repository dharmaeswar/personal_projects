from src.batch_stream_audit import audit_batch, audit_stream, schema_drift, reconcile


def test_batch_dupes_and_nulls():
    r = audit_batch([{"id": 1}, {"id": 1}, {"id": None}])
    assert r["duplicate_keys"] == [1] and r["null_key_rows"] == 1 and not r["ok"]


def test_stream_late_and_dupe():
    ev = [{"id": "a", "event_time": 0, "ingest_time": 10},
          {"id": "a", "event_time": 0, "ingest_time": 20},
          {"id": "b", "event_time": 0, "ingest_time": 9999}]
    r = audit_stream(ev)
    assert r["duplicate_ids"] == ["a"] and r["late_ids"] == ["b"]


def test_schema_drift():
    d = schema_drift(["id", "amount"], [{"id": 1, "extra": 2}])
    assert d == {"missing": ["amount"], "unexpected": ["extra"]}


def test_reconcile_diff():
    s = [{"id": 1, "amount": 10}, {"id": 2, "amount": 5}]
    t = [{"id": 1, "amount": 10}, {"id": 2, "amount": 4}]
    r = reconcile(s, t)
    assert r["diffs"] == {2: 1.0} and not r["ok"]
    assert reconcile(s, s)["ok"]
