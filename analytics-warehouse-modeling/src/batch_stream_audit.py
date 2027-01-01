"""Synthetic batch + event-stream data audit for a Data Engineer role.

Models ELT/ETL batch loads and real-time event streaming checks:
duplicate event ids, late events, schema drift, reconciliation.
No Spark/Scala run claimed; pure Python logic mirroring Spark-style
groupBy/aggregation semantics on synthetic records.
"""
from collections import Counter, defaultdict


def audit_batch(rows, key="id"):
    seen = Counter(r[key] for r in rows)
    dupes = sorted(k for k, c in seen.items() if c > 1)
    nulls = [r for r in rows if r.get(key) is None]
    return {"rows": len(rows), "duplicate_keys": dupes, "null_key_rows": len(nulls),
            "ok": not dupes and not nulls}


def audit_stream(events, watermark_lag_s=300):
    """Events: dicts with id, event_time, ingest_time (epoch seconds)."""
    ids = Counter(e["id"] for e in events)
    dupes = sorted(k for k, c in ids.items() if c > 1)
    late = [e["id"] for e in events if e["ingest_time"] - e["event_time"] > watermark_lag_s]
    return {"events": len(events), "duplicate_ids": dupes, "late_ids": sorted(late),
            "ok": not dupes and not late}


def schema_drift(expected, actual_rows):
    actual = set()
    for r in actual_rows:
        actual |= set(r.keys())
    return {"missing": sorted(set(expected) - actual),
            "unexpected": sorted(actual - set(expected))}


def reconcile(source_rows, target_rows, key="id", amount="amount"):
    def agg(rows):
        d = defaultdict(float)
        for r in rows:
            d[r[key]] += float(r.get(amount, 0))
        return dict(d)
    s, t = agg(source_rows), agg(target_rows)
    diffs = {k: round(s.get(k, 0) - t.get(k, 0), 2)
             for k in set(s) | set(t) if abs(s.get(k, 0) - t.get(k, 0)) > 0.005}
    return {"source_keys": len(s), "target_keys": len(t), "diffs": diffs, "ok": not diffs}
