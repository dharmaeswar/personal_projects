"""Backend/data pipeline helpers for synthetic healthcare records.

Demonstrates scalable ingestion, ETL optimization, observability metrics,
alerting, shard routing, replication lag checks, and sensitive-data masking.
All data is synthetic; no production healthcare system is claimed.
"""
from __future__ import annotations
import hashlib, re
from collections import Counter

def shard_for(patient_id: str, shards: int = 8) -> int:
    if shards <= 0: raise ValueError("shards must be positive")
    return int(hashlib.sha256(patient_id.encode()).hexdigest(), 16) % shards

def mask_sensitive(value: str) -> str:
    value = re.sub(r"\b\d{3}-\d{2}-\d{4}\b", "***-**-****", value)
    return re.sub(r"[\w.]+@[\w.]+", "***@***", value)

def ingest_batches(rows, batch_size=500):
    if batch_size <= 0: raise ValueError("batch_size must be positive")
    rows=list(rows)
    return [rows[i:i+batch_size] for i in range(0,len(rows),batch_size)]

def etl_transform(rows):
    out=[]
    for r in rows:
        if not r.get("patient_id") or not r.get("encounter_id"): continue
        out.append({"patient_id":str(r["patient_id"]).strip(),
                    "encounter_id":str(r["encounter_id"]).strip(),
                    "shard":shard_for(str(r["patient_id"])),
                    "value":float(r.get("value",0))})
    return out

def observability(rows):
    counts=Counter(r["shard"] for r in rows)
    return {"row_count":len(rows),"shards_used":len(counts),
            "max_shard_rows":max(counts.values(),default=0),
            "alert":len(rows)==0}

def replication_health(primary_lsn:int, replica_lsn:int, max_lag:int=100):
    lag=primary_lsn-replica_lsn
    return {"lag":lag,"healthy":0<=lag<=max_lag,"alert":lag>max_lag}

def performance_report(rows, elapsed_seconds:float):
    if elapsed_seconds<=0: raise ValueError("elapsed must be positive")
    return {"rows":len(rows),"rows_per_second":len(rows)/elapsed_seconds}
