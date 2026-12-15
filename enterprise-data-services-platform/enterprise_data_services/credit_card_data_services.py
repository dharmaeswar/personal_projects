"""Credit-card enterprise data services (synthetic data only).

Contract-first Data-as-a-Service layer over legacy card-account extracts:
ELT microbatch ingest with quarantine, PII masking before publish, an ODS
account summary, streaming-style decisioning features, and versioned
service contracts. Local Python/SQLite-style dicts only; no real bank,
cloud, Kafka, Hadoop, or warehouse system is called or claimed.
"""
from __future__ import annotations

import hashlib
from collections import defaultdict

CONTRACT_VERSION = "v1"
REQUIRED_FIELDS = ("account_id", "customer_id", "event_ts", "amount", "channel")


def mask_pii(value: str) -> str:
    """One-way mask for customer identifiers before publish."""
    return "cust_" + hashlib.sha256(value.encode()).hexdigest()[:12]


def validate_record(record: dict) -> list[str]:
    errors = []
    for field in REQUIRED_FIELDS:
        if record.get(field) in (None, ""):
            errors.append(f"missing:{field}")
    amount = record.get("amount")
    if amount is not None and (not isinstance(amount, (int, float)) or amount < 0):
        errors.append("invalid:amount")
    if record.get("channel") not in (None, "pos", "ecommerce", "atm", "branch"):
        errors.append("invalid:channel")
    return errors


def elt_microbatch(records: list[dict]) -> dict:
    """Land raw records, quarantine bad rows, dedupe by account+timestamp."""
    landed, quarantine, seen = [], [], set()
    for record in records:
        errors = validate_record(record)
        if errors:
            quarantine.append({"record": record, "errors": errors})
            continue
        key = (record["account_id"], record["event_ts"], record["amount"])
        if key in seen:
            quarantine.append({"record": record, "errors": ["duplicate"]})
            continue
        seen.add(key)
        landed.append({**record, "customer_id": mask_pii(str(record["customer_id"]))})
    return {"landed": landed, "quarantine": quarantine}


def ods_account_summary(landed: list[dict]) -> list[dict]:
    """Operational data store summary: spend and txn count per account."""
    totals: dict[str, dict] = {}
    for row in landed:
        entry = totals.setdefault(
            row["account_id"],
            {"account_id": row["account_id"], "customer_id": row["customer_id"],
             "txn_count": 0, "total_amount": 0.0, "channels": set()},
        )
        entry["txn_count"] += 1
        entry["total_amount"] = round(entry["total_amount"] + float(row["amount"]), 2)
        entry["channels"].add(row["channel"])
    return [
        {**e, "channels": sorted(e["channels"])}
        for e in sorted(totals.values(), key=lambda x: x["account_id"])
    ]


def decisioning_features(landed: list[dict]) -> list[dict]:
    """Batch features for a decisioning/AI consumer: velocity + channel mix."""
    by_account: dict[str, list[dict]] = defaultdict(list)
    for row in landed:
        by_account[row["account_id"]].append(row)
    features = []
    for account_id, rows in sorted(by_account.items()):
        amounts = [float(r["amount"]) for r in rows]
        features.append({
            "account_id": account_id,
            "txn_velocity": len(rows),
            "avg_amount": round(sum(amounts) / len(amounts), 2),
            "max_amount": max(amounts),
            "ecommerce_share": round(
                sum(1 for r in rows if r["channel"] == "ecommerce") / len(rows), 4),
        })
    return features


def serve(contract: str, version: str, landed: list[dict]) -> dict:
    """Versioned DaaS dispatch; unknown contract/version fails explicitly."""
    if version != CONTRACT_VERSION:
        return {"ok": False, "error": "unsupported_version", "version": version}
    if contract == "account_summary":
        return {"ok": True, "contract": contract, "data": ods_account_summary(landed)}
    if contract == "decisioning_features":
        return {"ok": True, "contract": contract, "data": decisioning_features(landed)}
    return {"ok": False, "error": "unknown_contract", "contract": contract}


def pipeline_report(records: list[dict]) -> dict:
    result = elt_microbatch(records)
    return {
        "input_rows": len(records),
        "landed_rows": len(result["landed"]),
        "quarantined_rows": len(result["quarantine"]),
        "accounts": len(ods_account_summary(result["landed"])),
        "contract_version": CONTRACT_VERSION,
    }
