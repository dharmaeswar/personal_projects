"""Synthetic application-log pipeline: parse unstructured log events,
validate, quarantine bad rows, build dimensional daily aggregates.
No Google internal tools (Flume/Dataflow/Beam/Qubos/PLX/F1) claimed."""
from collections import Counter, defaultdict

def parse_log_event(row):
    if not isinstance(row, dict): return None, "not_a_record"
    for f in ("event_id","ts","product","event_type"):
        if not row.get(f): return None, f"missing_{f}"
    return {k: row[k] for k in ("event_id","ts","product","event_type")}, None

def run_log_pipeline(rows):
    clean, quarantine, seen = [], [], set()
    for r in rows:
        parsed, reason = parse_log_event(r)
        if reason: quarantine.append((r, reason)); continue
        if parsed["event_id"] in seen: quarantine.append((r,"duplicate_event_id")); continue
        seen.add(parsed["event_id"]); clean.append(parsed)
    daily = defaultdict(Counter)
    for e in clean:
        daily[(e["ts"][:10], e["product"])][e["event_type"]] += 1
    mart = [{"date":d,"product":p,"event_type":t,"events":c}
            for (d,p),counts in sorted(daily.items()) for t,c in sorted(counts.items())]
    return {"clean":clean,"quarantine":quarantine,"mart":mart,
            "reconciled": sum(m["events"] for m in mart)==len(clean)}
