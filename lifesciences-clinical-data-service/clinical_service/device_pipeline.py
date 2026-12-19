"""Synthetic medical-device telemetry ETL with quarantine and reconciliation."""
from collections import Counter, defaultdict
import hashlib, json

REQUIRED=("device_id","subject_id","recorded_at","signal_mv")

def transform(rows):
    clean=[]; quarantine=[]; seen=set()
    for row in rows:
        reason=None
        if any(row.get(k) in (None,"") for k in REQUIRED): reason="missing_required"
        elif not isinstance(row["signal_mv"],(int,float)) or not -10 <= row["signal_mv"] <= 10: reason="signal_out_of_range"
        key=(row.get("device_id"),row.get("recorded_at"))
        if reason is None and key in seen: reason="duplicate_device_timestamp"
        if reason: quarantine.append({**row,"reason":reason}); continue
        seen.add(key)
        clean.append({**row,"signal_mv":round(float(row["signal_mv"]),4),
                      "record_hash":hashlib.sha256(json.dumps(row,sort_keys=True).encode()).hexdigest()})
    return clean,quarantine

def summarize(clean):
    groups=defaultdict(list)
    for r in clean: groups[r["device_id"]].append(r["signal_mv"])
    return {d:{"count":len(v),"mean_signal_mv":round(sum(v)/len(v),4)} for d,v in sorted(groups.items())}

def reconcile(rows,clean,quarantine):
    return {"input":len(rows),"clean":len(clean),"quarantined":len(quarantine),
            "balanced":len(rows)==len(clean)+len(quarantine),
            "reasons":dict(Counter(r["reason"] for r in quarantine))}
