"""Commercial data-platform batch + near-real-time pipeline (synthetic).

Added Dec 22, 2026 for a Data Engineer role modernizing a commercial
business data platform (scalable pipelines, integration, reporting,
batch + near real-time, data quality/automation, reliable secure
production operations): legacy batch extracts and event-shaped updates
land in one canonical model, CDC-style merge keeps the newest version
per key, a watermark makes replays idempotent, bad rows quarantine
with reasons, restricted identifiers are hashed before publish, and
gold aggregates reconcile back to clean rows.

Standard library only, synthetic data only. No GCP account, BigQuery,
Composer, Dataflow, Dataproc, Pub/Sub, Cloud Storage/SQL, GKE, Kafka,
MongoDB or Spark cluster is used or claimed; each step names the
production step it mirrors (orchestrated PySpark/SQL on a cloud
platform, warehouse merge, streaming ingest).
"""
from __future__ import annotations

import hashlib
from collections import defaultdict

CANONICAL_FIELDS = ("record_id", "account", "region", "period", "amount", "updated_at", "source")
RESTRICTED_FIELDS = {"member_id", "tax_id"}  # hashed, never published raw
ALLOWED_REGIONS = {"NE", "SE", "MW", "W"}


def _batch_rows():
    """Mirror a legacy batch extract (nightly flat-file load)."""
    return [
        {"record_id": "R-1", "account": "A-100", "region": "NE", "period": "2026-11",
         "amount": "1000.00", "updated_at": "2026-12-01T00:00:00", "member_id": "M-1"},
        {"record_id": "R-2", "account": "A-100", "region": "NE", "period": "2026-11",
         "amount": "250.50", "updated_at": "2026-12-01T00:00:00", "member_id": "M-2"},
        {"record_id": "R-3", "account": "A-200", "region": "XX", "period": "2026-11",
         "amount": "75.00", "updated_at": "2026-12-01T00:00:00", "member_id": "M-3"},
        {"record_id": "R-4", "account": "A-200", "region": "SE", "period": "2026-13",
         "amount": "75.00", "updated_at": "2026-12-01T00:00:00", "member_id": "M-4"},
    ]


def _event_rows():
    """Mirror near-real-time events: an update to R-1, a new R-5, a stale R-2."""
    return [
        {"id": "R-1", "acct": "A-100", "region": "NE", "period": "2026-11", "amt": 1100.0,
         "ts": "2026-12-02T09:00:00", "memberId": "M-1"},
        {"id": "R-5", "acct": "A-300", "region": "MW", "period": "2026-11", "amt": 400.0,
         "ts": "2026-12-02T09:05:00", "memberId": "M-5"},
        {"id": "R-2", "acct": "A-100", "region": "NE", "period": "2026-11", "amt": 999.0,
         "ts": "2026-11-30T09:00:00", "memberId": "M-2"},  # stale: older than batch
        {"id": "R-6", "acct": "A-300", "region": "MW", "period": "2026-11", "amt": None,
         "ts": "2026-12-02T09:10:00", "memberId": "M-6"},
    ]


def _canonical_batch(row):
    return {"record_id": row["record_id"], "account": row["account"], "region": row["region"],
            "period": row["period"], "amount": row["amount"], "updated_at": row["updated_at"],
            "source": "batch", "_restricted": row.get("member_id")}


def _canonical_event(row):
    return {"record_id": row["id"], "account": row["acct"], "region": row["region"],
            "period": row["period"], "amount": row["amt"], "updated_at": row["ts"],
            "source": "event", "_restricted": row.get("memberId")}


def _validate(row):
    """Return a quarantine reason or None (mirrors DQ checks before merge)."""
    if not row["record_id"] or not row["account"]:
        return "missing_key"
    if row["region"] not in ALLOWED_REGIONS:
        return "unknown_region"
    try:
        year, month = row["period"].split("-")
        if not (1 <= int(month) <= 12 and len(year) == 4):
            return "invalid_period"
    except (ValueError, AttributeError):
        return "invalid_period"
    if row["amount"] is None:
        return "missing_amount"
    try:
        float(row["amount"])
    except (TypeError, ValueError):
        return "invalid_amount"
    return None


def _hash(value):
    return hashlib.sha256(str(value).encode()).hexdigest()[:12] if value else None


def run_pipeline(batch=None, events=None, watermark="2026-11-01T00:00:00"):
    """Batch load + event merge; returns clean/quarantine/gold/watermark.

    Mirrors: scheduled batch ETL, streaming ingest, warehouse CDC merge
    (newest updated_at wins), DQ quarantine, gold reporting aggregates.
    Events at or before the watermark are skipped, so replaying the same
    window is idempotent.
    """
    raw = [_canonical_batch(r) for r in (batch if batch is not None else _batch_rows())]
    raw += [_canonical_event(r) for r in (events if events is not None else _event_rows())]
    clean_by_key, quarantine, skipped_stale = {}, [], 0
    new_watermark = watermark
    for row in raw:
        if row["source"] == "event" and row["updated_at"] <= watermark:
            skipped_stale += 1
            continue
        reason = _validate(row)
        if reason:
            quarantine.append({**{k: row[k] for k in CANONICAL_FIELDS}, "reason": reason})
            continue
        restricted = row.pop("_restricted")
        row = {**row, "amount": round(float(row["amount"]), 2),
               "member_hash": _hash(restricted)}
        existing = clean_by_key.get(row["record_id"])
        if existing is None or row["updated_at"] > existing["updated_at"]:
            clean_by_key[row["record_id"]] = row
        elif row["updated_at"] < existing["updated_at"]:
            skipped_stale += 1  # stale version loses the CDC merge
        new_watermark = max(new_watermark, row["updated_at"])
    clean = sorted(clean_by_key.values(), key=lambda r: r["record_id"])
    gold_map = defaultdict(float)
    for row in clean:
        gold_map[(row["account"], row["region"], row["period"])] += row["amount"]
    gold = [{"account": a, "region": r, "period": p, "total_amount": round(t, 2)}
            for (a, r, p), t in sorted(gold_map.items())]
    reconciled = round(sum(g["total_amount"] for g in gold), 2) == round(
        sum(r["amount"] for r in clean), 2)
    return {"raw": len(raw), "clean": clean, "quarantine": quarantine, "gold": gold,
            "reconciled": reconciled, "skipped_stale": skipped_stale,
            "watermark": new_watermark}


if __name__ == "__main__":
    result = run_pipeline()
    print(f"raw={result['raw']} clean={len(result['clean'])} "
          f"quarantined={len(result['quarantine'])} gold_rows={len(result['gold'])} "
          f"reconciled={result['reconciled']} watermark={result['watermark']}")
