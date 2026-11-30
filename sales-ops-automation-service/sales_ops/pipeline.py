"""Enterprise-system sync pipeline: ingest, validate, dedupe, reconcile.

A nightly-style sync pulls opportunity records from a core enterprise
system (here: plain JSON records, as if read from that system's export),
validates each one, skips duplicates by external id, and upserts the rest
into the CRM store. A reconciliation pass then compares the CRM store with
the source and names every gap: records missing from the CRM, stale
amounts, and opportunities whose account no longer exists upstream.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from .models import STAGES, to_decimal


@dataclass
class SyncReport:
    ingested: int = 0
    created: int = 0
    updated: int = 0
    skipped_duplicates: int = 0
    errors: list = field(default_factory=list)

    def as_dict(self):
        return {
            "ingested": self.ingested,
            "created": self.created,
            "updated": self.updated,
            "skipped_duplicates": self.skipped_duplicates,
            "errors": self.errors,
        }


def _validate_record(record: dict) -> list[str]:
    problems = []
    for key in ("external_id", "account_name", "name", "stage", "amount", "close_date"):
        if key not in record or record[key] in (None, ""):
            problems.append(f"missing {key}")
    if "stage" in record and record.get("stage") not in STAGES:
        problems.append(f"unknown stage: {record.get('stage')!r}")
    if "amount" in record and record.get("amount") not in (None, ""):
        try:
            if to_decimal(record["amount"]) < 0:
                problems.append("amount cannot be negative")
        except ValueError:
            problems.append(f"amount is not a number: {record.get('amount')!r}")
    return problems


def ingest(records: list[dict], store, *, owner_email: str) -> SyncReport:
    """Load source records into the store; never fail the whole batch on one bad row."""
    report = SyncReport()
    seen_external_ids: set[str] = set()
    for record in records:
        report.ingested += 1
        problems = _validate_record(record)
        if problems:
            report.errors.append({"external_id": record.get("external_id"),
                                  "problems": problems})
            continue
        external_id = record["external_id"]
        if external_id in seen_external_ids:
            report.skipped_duplicates += 1
            continue
        seen_external_ids.add(external_id)
        # Match or create the account by name, then upsert the opportunity.
        account = next(
            (a for a in store.accounts.values()
             if a.name.lower() == record["account_name"].strip().lower()),
            None,
        )
        if account is None:
            account = store.create_account(
                name=record["account_name"], industry=record.get("industry", "Unknown"),
                state=record.get("state", "Unknown"), segment=record.get("segment", "smb"),
                owner_email=owner_email,
            )
        existing = next(
            (o for o in store.opportunities.values()
             if o.name.lower() == record["name"].strip().lower()
             and o.account_id == account.id),
            None,
        )
        if existing is None:
            store.create_opportunity(
                account_id=account.id, name=record["name"], stage=record["stage"],
                amount=record["amount"], close_date=record["close_date"],
                owner_email=owner_email,
            )
            report.created += 1
        else:
            existing.amount = to_decimal(record["amount"])
            existing.close_date = record["close_date"]
            report.updated += 1
    return report


def reconcile(store, source_records: list[dict]) -> dict:
    """Compare the CRM store with the source system and name every gap."""
    source_by_name = {r["name"].strip().lower(): r for r in source_records
                      if isinstance(r, dict) and r.get("name")}
    findings = {"missing_in_crm": [], "stale_amounts": [], "orphan_opportunities": []}
    for name, record in source_by_name.items():
        match = next(
            (o for o in store.opportunities.values() if o.name.lower() == name),
            None,
        )
        if match is None:
            findings["missing_in_crm"].append(record.get("external_id", name))
            continue
        try:
            source_amount = to_decimal(record["amount"])
        except (ValueError, KeyError, TypeError):
            continue  # bad source amount: ingest already reported it as an error
        if match.amount != source_amount:
            findings["stale_amounts"].append(
                {"opportunity": match.name, "crm_amount": str(match.amount),
                 "source_amount": str(source_amount)}
            )
    source_names = set(source_by_name)
    for opp in store.opportunities.values():
        if opp.name.lower() not in source_names:
            findings["orphan_opportunities"].append(opp.name)
    return findings
