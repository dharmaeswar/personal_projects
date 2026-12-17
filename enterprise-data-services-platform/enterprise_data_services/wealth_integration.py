"""Wealth enterprise data-integration API (synthetic, offline).

Mirrors a Wealth Engineering data-integration surface: governed, reusable
Wealth data products exposed through versioned APIs. Source account/holding
feeds are validated and quarantined, deduplicated PySpark-style (latest
ingest wins per key), aggregated into an advisor/client data product, and
served through scoped, audited API calls. An LLM-style summary helper is
extractive only: it answers from retrieved records with citations and
refuses when evidence is missing. No network, model, or real client data.
"""
from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, field

REQUIRED_FIELDS = ("account_id", "advisor_id", "product", "balance", "as_of")
KNOWN_PRODUCTS = {"annuity", "brokerage", "retirement", "insurance"}


@dataclass
class AuditLog:
    entries: list = field(default_factory=list)

    def record(self, caller, action, outcome, latency_ms):
        self.entries.append({"caller": caller, "action": action,
                             "outcome": outcome, "latency_ms": round(latency_ms, 3)})


def validate_record(rec):
    """Return list of contract violations (empty = valid)."""
    errors = []
    for f in REQUIRED_FIELDS:
        if rec.get(f) in (None, ""):
            errors.append(f"missing:{f}")
    if rec.get("product") not in KNOWN_PRODUCTS and rec.get("product"):
        errors.append("unknown_product")
    bal = rec.get("balance")
    if bal is not None and (not isinstance(bal, (int, float)) or bal < 0):
        errors.append("bad_balance")
    return errors


def integrate(records):
    """Validate, quarantine bad rows, dedupe latest-ingest-wins per account."""
    valid, quarantined = [], []
    for rec in records:
        errs = validate_record(rec)
        (quarantined if errs else valid).append(
            {"record": rec, "errors": errs} if errs else rec)
    latest = {}
    for rec in valid:  # PySpark-style window: row_number over account, ingest desc
        key = rec["account_id"]
        if key not in latest or rec.get("ingest_seq", 0) >= latest[key].get("ingest_seq", 0):
            latest[key] = rec
    return {"accounts": list(latest.values()), "quarantined": quarantined,
            "input_count": len(records)}


def advisor_data_product(accounts):
    """Reusable governed aggregate: balances by advisor and product."""
    out = {}
    for a in accounts:
        slot = out.setdefault(a["advisor_id"], {"accounts": 0, "total_balance": 0.0,
                                                "by_product": {}})
        slot["accounts"] += 1
        slot["total_balance"] = round(slot["total_balance"] + a["balance"], 2)
        slot["by_product"][a["product"]] = round(
            slot["by_product"].get(a["product"], 0.0) + a["balance"], 2)
    return out


class WealthDataAPI:
    """Versioned, scoped, audited API over the integrated data product."""

    VERSION = "v1"
    SCOPES = {"read:advisor_summary", "read:account"}

    def __init__(self, accounts):
        self._accounts = {a["account_id"]: a for a in accounts}
        self._product = advisor_data_product(accounts)
        self.audit = AuditLog()

    def _call(self, caller, scopes, needed, action, fn):
        start = time.perf_counter()
        if needed not in scopes:
            self.audit.record(caller, action, "forbidden", (time.perf_counter() - start) * 1000)
            return {"status": 403, "error": "missing_scope", "needed": needed}
        result = fn()
        outcome = "ok" if result.get("status") == 200 else "not_found"
        self.audit.record(caller, action, outcome, (time.perf_counter() - start) * 1000)
        return result

    def get_advisor_summary(self, caller, scopes, advisor_id):
        def fn():
            if advisor_id not in self._product:
                return {"status": 404, "error": "advisor_not_found"}
            body = dict(self._product[advisor_id])
            body["version"] = self.VERSION
            body["etag"] = hashlib.sha256(repr(sorted(body.items())).encode()).hexdigest()[:12]
            return {"status": 200, "data": body}
        return self._call(caller, scopes, "read:advisor_summary", "get_advisor_summary", fn)

    def get_account(self, caller, scopes, account_id):
        def fn():
            if account_id not in self._accounts:
                return {"status": 404, "error": "account_not_found"}
            a = self._accounts[account_id]
            # Never expose raw identifiers beyond the governed fields.
            return {"status": 200, "data": {k: a[k] for k in
                    ("account_id", "advisor_id", "product", "balance", "as_of")}}
        return self._call(caller, scopes, "read:account", "get_account", fn)


def llm_summary(accounts, advisor_id):
    """Extractive LLM-style summary: cite records, refuse without evidence."""
    rows = [a for a in accounts if a["advisor_id"] == advisor_id]
    if not rows:
        return {"answer": None, "refused": True, "reason": "no_evidence"}
    total = round(sum(a["balance"] for a in rows), 2)
    cites = [a["account_id"] for a in rows]
    return {"answer": f"Advisor {advisor_id} serves {len(rows)} accounts "
                      f"totalling {total:.2f}.",
            "refused": False, "citations": cites}
