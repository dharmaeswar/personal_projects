"""Replication Service module — SAP Business Data Cloud style ingestion.

Mirrors the Replication Service team pattern from the SAP AI Data Engineer
posting (REF5670Z): batch and streaming ingestion pipelines that move data
from heterogeneous source systems into a governed data lake, producing
AI/ML-ready datasets. Everything runs locally on plain Python dicts — no
Spark cluster, no SAP system, no real customer data. Every function names
the production operation it mirrors so the logic maps one-to-one onto a
real Spark Connect job.

Covered here:
- PII masking / hashing / redaction before a row lands in the lake
- Role-based access control on target tables
- Append-only audit logging of every pipeline action
- Cost metering (compute, storage, egress) per pipeline run
- Partition and caching advice for target tables
- Spark Connect job specs (validated, never submitted to a cluster)
- Batch + streaming-micro-batch replication runs with quality gates
"""

from __future__ import annotations

import hashlib
import math
import re
from datetime import datetime, timezone

# ---------------------------------------------------------------------------
# Seeded source data (synthetic; no real person or company data)
# ---------------------------------------------------------------------------

SOURCE_SYSTEMS = ("sap-s4", "salesforce-crm", "third-party-orders")


def seed_source_rows():
    """48 seeded source rows across 3 systems; 4 carry planted defects."""
    rows = []
    for i in range(48):
        system = SOURCE_SYSTEMS[i % 3]
        rows.append(
            {
                "record_id": f"SRC-{i + 1:03d}",
                "source_system": system,
                "customer_name": f"Customer {i + 1}",
                "customer_email": f"customer{i + 1}@example.com",
                "customer_phone": f"+1-716-555-{1000 + i:04d}",
                "order_amount": round(25.0 + (i * 37.5) % 900, 2),
                "currency": "USD",
                "event_date": f"2026-11-{1 + (i % 28):02d}",
                "region": ("NA", "EU", "APAC")[i % 3],
            }
        )
    # Planted defects: 2 bad amounts, 1 missing email, 1 unknown system.
    rows[5]["order_amount"] = -40.0
    rows[11]["order_amount"] = 0.0
    rows[17]["customer_email"] = ""
    rows[23]["source_system"] = "unknown-legacy"
    return rows


# ---------------------------------------------------------------------------
# PII masking
# ---------------------------------------------------------------------------

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^\+?[\d\-\s()]{7,}$")


def mask_value(value, method):
    """Mask one value. Methods: 'mask' (keep shape), 'hash' (SHA-256),
    'redact' (drop to None). Unknown method raises ValueError."""
    if value is None or value == "":
        return None
    if method == "mask":
        text = str(value)
        if "@" in text:  # email: keep domain, mask local part
            local, _, domain = text.partition("@")
            return "***@" + domain
        if len(text) > 4:  # phone / free text: keep last 4 chars
            return "*" * (len(text) - 4) + text[-4:]
        return "****"
    if method == "hash":
        return hashlib.sha256(str(value).encode("utf-8")).hexdigest()[:16]
    if method == "redact":
        return None
    raise ValueError(f"unknown masking method: {method!r}")


def apply_masking(record, policy):
    """Apply a per-column masking policy, e.g.
    {'customer_email': 'mask', 'customer_phone': 'hash'}. Columns absent
    from the policy pass through unchanged. Returns a new dict."""
    out = dict(record)
    for column, method in policy.items():
        if column in out:
            out[column] = mask_value(out[column], method)
    return out


# ---------------------------------------------------------------------------
# Access control
# ---------------------------------------------------------------------------

def check_access(role, table, grants):
    """Role-based access check. grants maps role -> set of tables the role
    may read. Returns (allowed, reason)."""
    allowed_tables = grants.get(role, set())
    if table in allowed_tables:
        return True, "allowed"
    return False, f"role {role!r} has no grant on table {table!r}"


# ---------------------------------------------------------------------------
# Audit logging
# ---------------------------------------------------------------------------

def audit_event(log, action, actor, detail):
    """Append one immutable audit entry and return it. The log is a list;
    entries are never mutated in place after append."""
    entry = {
        "seq": len(log) + 1,
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "action": action,
        "actor": actor,
        "detail": detail,
    }
    log.append(entry)
    return entry


# ---------------------------------------------------------------------------
# Cost metering
# ---------------------------------------------------------------------------

COMPUTE_RATE_PER_MIN = 0.12   # $ per compute-minute
STORAGE_RATE_PER_GB = 0.023   # $ per GB-month
EGRESS_RATE_PER_GB = 0.09     # $ per GB egressed


def estimate_cost(rows, bytes_in, compute_minutes, egress_gb):
    """Cost estimate for one pipeline run. Returns a dict with the three
    cost lines and the total, all rounded to 4 decimals."""
    compute = round(compute_minutes * COMPUTE_RATE_PER_MIN, 4)
    storage = round((bytes_in / (1024 ** 3)) * STORAGE_RATE_PER_GB, 4)
    egress = round(egress_gb * EGRESS_RATE_PER_GB, 4)
    return {
        "rows": rows,
        "compute_usd": compute,
        "storage_usd": storage,
        "egress_usd": egress,
        "total_usd": round(compute + storage + egress, 4),
    }


# ---------------------------------------------------------------------------
# Partitioning and caching advice
# ---------------------------------------------------------------------------

def partition_plan(total_bytes, target_mb=128):
    """Partition advice for a target table. Mirrors Spark's
    repartition/coalesce sizing: one partition per ~128 MB, at least 1.
    Also advises caching when the table is small enough to fit in memory."""
    target_bytes = target_mb * 1024 * 1024
    partitions = max(1, math.ceil(total_bytes / target_bytes))
    return {
        "total_bytes": total_bytes,
        "target_mb": target_mb,
        "partitions": partitions,
        "cache_recommended": total_bytes <= 512 * 1024 * 1024,
        "advice": (
            "cache" if total_bytes <= 512 * 1024 * 1024
            else "partition by event_date; do not cache"
        ),
    }


# ---------------------------------------------------------------------------
# Spark Connect job spec
# ---------------------------------------------------------------------------

REQUIRED_JOB_FIELDS = ("job_name", "entry_point", "mode")


def spark_connect_job(job_name, entry_point, mode="batch", params=None):
    """Build and validate a Spark Connect job spec. mode is 'batch' or
    'streaming'; entry_point names the job module. Nothing is submitted —
    this returns the validated spec a Spark Connect client would send."""
    if mode not in ("batch", "streaming"):
        raise ValueError(f"mode must be 'batch' or 'streaming', got {mode!r}")
    if not job_name or not entry_point:
        raise ValueError("job_name and entry_point are required")
    spec = {
        "job_name": job_name,
        "entry_point": entry_point,
        "mode": mode,
        "params": dict(params or {}),
        "spark_connect": True,
        "status": "validated-not-submitted",
    }
    missing = [f for f in REQUIRED_JOB_FIELDS if f not in spec]
    if missing:
        raise ValueError(f"missing required job fields: {missing}")
    return spec


# ---------------------------------------------------------------------------
# Replication runs
# ---------------------------------------------------------------------------

REQUIRED_COLUMNS = (
    "record_id", "source_system", "customer_email",
    "order_amount", "event_date",
)


def validate_row(row):
    """Quality gate for one source row. Returns a list of failure reasons
    (empty = valid)."""
    failures = []
    for col in REQUIRED_COLUMNS:
        if col not in row or row[col] in (None, ""):
            failures.append(f"missing {col}")
    if isinstance(row.get("order_amount"), (int, float)):
        if row["order_amount"] <= 0:
            failures.append("order_amount must be > 0")
    if row.get("customer_email") and not EMAIL_RE.match(str(row["customer_email"])):
        failures.append("customer_email malformed")
    if row.get("source_system") not in SOURCE_SYSTEMS:
        failures.append(f"unknown source_system {row.get('source_system')!r}")
    return failures


def replicate_batch(source_rows, masking_policy, grants, role,
                    target_table="lake.orders_ai_ready"):
    """Replicate one batch: validate, mask PII, access-check, land rows.
    Returns (landed_rows, quarantined, audit_log, cost)."""
    allowed, reason = check_access(role, target_table, grants)
    log = []
    if not allowed:
        audit_event(log, "access_denied", role,
                    f"{target_table}: {reason}")
        return [], list(source_rows), log, estimate_cost(0, 0, 0, 0.0)
    audit_event(log, "replication_started", role,
                f"{len(source_rows)} rows -> {target_table}")
    landed, quarantined = [], []
    for row in source_rows:
        failures = validate_row(row)
        if failures:
            quarantined.append({"row": row, "reasons": failures})
            audit_event(log, "row_quarantined", role,
                        f"{row.get('record_id')}: {'; '.join(failures)}")
            continue
        landed.append(apply_masking(row, masking_policy))
    bytes_in = sum(len(str(r)) for r in landed)
    cost = estimate_cost(len(landed), bytes_in,
                         compute_minutes=max(1, len(landed) // 10),
                         egress_gb=round(bytes_in / (1024 ** 3), 6))
    audit_event(log, "replication_finished", role,
                f"landed={len(landed)} quarantined={len(quarantined)} "
                f"cost_usd={cost['total_usd']}")
    return landed, quarantined, log, cost


def replicate_stream(micro_batches, masking_policy, grants, role,
                     target_table="lake.orders_ai_ready"):
    """Streaming replication: run replicate_batch per micro-batch and roll
    the counts up. Returns a summary dict."""
    total_landed, total_quarantined = [], []
    all_log, total_cost = [], {"compute_usd": 0.0, "storage_usd": 0.0,
                               "egress_usd": 0.0, "total_usd": 0.0}
    for i, batch in enumerate(micro_batches):
        landed, quarantined, log, cost = replicate_batch(
            batch, masking_policy, grants, role, target_table)
        total_landed.extend(landed)
        total_quarantined.extend(quarantined)
        all_log.extend(log)
        for key in ("compute_usd", "storage_usd", "egress_usd", "total_usd"):
            total_cost[key] = round(total_cost[key] + cost[key], 4)
        audit_event(all_log, "micro_batch_finished", role,
                    f"batch {i + 1}: landed={len(landed)} "
                    f"quarantined={len(quarantined)}")
    return {
        "landed": total_landed,
        "quarantined": total_quarantined,
        "audit_log": all_log,
        "total_cost": total_cost,
        "micro_batches": len(micro_batches),
    }
