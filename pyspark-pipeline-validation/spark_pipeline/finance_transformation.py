"""Finance-transformation ETL over synthetic multi-source records.

Added Dec 21, 2026 for a Tax Technology / Finance Transformation Data
Engineer (Analyst) role: integrate flat-file, API-shaped and database-shaped
finance records into one canonical model, run ETL/ELT quality checks with
quarantine, keep lineage and access controls, and publish reconciled gold
aggregates plus a trusted, AI-ready dataset (documented fields, no raw
restricted identifiers).

Standard library only, synthetic data only. No Airflow/Luigi, Collibra,
Informatica, Snowflake, embeddings/vector database, NoSQL store, cloud
account or tax system is used or claimed; each step names the production
step it mirrors (orchestrated PySpark/SQL job on Databricks/BigQuery/AWS).
"""
from __future__ import annotations

import hashlib
from collections import defaultdict

# Canonical finance model: one row per journal/ledger entry.
CANONICAL_FIELDS = ("entry_id", "entity", "account", "period", "amount", "currency", "source")
RESTRICTED_FIELDS = {"tax_id", "bank_account"}  # never published to gold/AI layer
ALLOWED_CURRENCIES = {"USD", "EUR", "GBP"}
ALLOWED_ENTITIES = {"ENT-100", "ENT-200", "ENT-300"}


def _flat_file_rows():
    """Mirror a flat-file extract (ERP journal dump)."""
    return [
        {"entry_id": "JE-1", "entity": "ENT-100", "account": "6100", "period": "2026-11", "amount": "1200.00", "currency": "USD", "tax_id": "12-3456789"},
        {"entry_id": "JE-2", "entity": "ENT-100", "account": "6200", "period": "2026-11", "amount": "-300.50", "currency": "USD", "tax_id": "12-3456789"},
        {"entry_id": "JE-3", "entity": "ENT-999", "account": "6100", "period": "2026-11", "amount": "50.00", "currency": "USD", "tax_id": "98-7654321"},
        {"entry_id": "JE-4", "entity": "ENT-200", "account": "6100", "period": "2026-13", "amount": "75.00", "currency": "USD", "tax_id": "11-2223333"},
    ]


def _api_rows():
    """Mirror a paginated API payload (subledger service), already parsed."""
    return [
        {"id": "JE-5", "entityCode": "ENT-200", "glAccount": "6100", "period": "2026-11", "amt": 900.0, "ccy": "EUR"},
        {"id": "JE-1", "entityCode": "ENT-100", "glAccount": "6100", "period": "2026-11", "amt": 1200.0, "ccy": "USD"},  # duplicate of JE-1
        {"id": "JE-6", "entityCode": "ENT-300", "glAccount": "6300", "period": "2026-11", "amt": None, "ccy": "USD"},
    ]


def _database_rows():
    """Mirror a database extract (relational warehouse staging table)."""
    return [
        {"entry_id": "JE-7", "entity": "ENT-300", "account": "6200", "period": "2026-11", "amount": 450.25, "currency": "GBP"},
        {"entry_id": "JE-8", "entity": "ENT-300", "account": "6200", "period": "2026-11", "amount": 10.0, "currency": "JPY"},
    ]


def to_canonical(source, row):
    """Map one source row onto the canonical model; restricted fields dropped."""
    if source == "api":
        out = {"entry_id": row.get("id"), "entity": row.get("entityCode"),
               "account": row.get("glAccount"), "period": row.get("period"),
               "amount": row.get("amt"), "currency": row.get("ccy"), "source": source}
    else:
        out = {"entry_id": row.get("entry_id"), "entity": row.get("entity"),
               "account": row.get("account"), "period": row.get("period"),
               "amount": row.get("amount"), "currency": row.get("currency"), "source": source}
    if isinstance(out["amount"], str):
        try:
            out["amount"] = float(out["amount"])
        except ValueError:
            out["amount"] = None
    return {k: out[k] for k in CANONICAL_FIELDS}


def validate(rows):
    """DQ checks; returns (clean, quarantine[(row, reason)])."""
    clean, quarantine, seen = [], [], set()
    for r in rows:
        reason = None
        if not r["entry_id"] or r["amount"] is None:
            reason = "missing_required"
        elif r["entry_id"] in seen:
            reason = "duplicate_entry_id"
        elif r["entity"] not in ALLOWED_ENTITIES:
            reason = "unknown_entity"
        elif r["currency"] not in ALLOWED_CURRENCIES:
            reason = "unsupported_currency"
        elif len(str(r["period"])) != 7 or not (1 <= int(str(r["period"])[5:7]) <= 12):
            reason = "invalid_period"
        if reason:
            quarantine.append((r, reason))
        else:
            seen.add(r["entry_id"])
            clean.append(r)
    return clean, quarantine


def gold_aggregates(clean):
    """Gold layer: totals by entity/account/period/currency for reporting."""
    totals = defaultdict(float)
    for r in clean:
        totals[(r["entity"], r["account"], r["period"], r["currency"])] += r["amount"]
    return [{"entity": k[0], "account": k[1], "period": k[2], "currency": k[3],
             "total_amount": round(v, 2)} for k, v in sorted(totals.items())]


def trusted_ai_dataset(clean):
    """AI-ready rows: documented canonical fields only, entity hashed.

    Prepares trusted data for AI/GenAI use cases; no embeddings or vector
    database is built or claimed.
    """
    return [{"entry_id": r["entry_id"],
             "entity_hash": hashlib.sha256(r["entity"].encode()).hexdigest()[:12],
             "account": r["account"], "period": r["period"],
             "amount": r["amount"], "currency": r["currency"]} for r in clean]


def run_pipeline():
    raw = ([("flat_file", r) for r in _flat_file_rows()]
           + [("api", r) for r in _api_rows()]
           + [("database", r) for r in _database_rows()])
    canonical = [to_canonical(s, r) for s, r in raw]
    clean, quarantine = validate(canonical)
    gold = gold_aggregates(clean)
    lineage = [{"entry_id": r["entry_id"], "source": r["source"],
                "transform": "to_canonical>validate>gold"} for r in clean]
    # Reconciliation: gold totals must equal clean totals per currency.
    clean_by_ccy = defaultdict(float)
    for r in clean:
        clean_by_ccy[r["currency"]] += r["amount"]
    gold_by_ccy = defaultdict(float)
    for g in gold:
        gold_by_ccy[g["currency"]] += g["total_amount"]
    reconciled = all(abs(clean_by_ccy[c] - gold_by_ccy[c]) < 0.01 for c in clean_by_ccy)
    return {"raw": len(raw), "clean": clean, "quarantine": quarantine,
            "gold": gold, "lineage": lineage,
            "ai_dataset": trusted_ai_dataset(clean), "reconciled": reconciled}


if __name__ == "__main__":
    result = run_pipeline()
    print(f"raw={result['raw']} clean={len(result['clean'])} "
          f"quarantined={len(result['quarantine'])} gold_rows={len(result['gold'])} "
          f"reconciled={result['reconciled']}")
    for row, reason in result["quarantine"]:
        print(f"  quarantine {row['entry_id']}: {reason}")
