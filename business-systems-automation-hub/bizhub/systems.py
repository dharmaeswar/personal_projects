"""Business-system adapters.

Each adapter stands in for one of the core business systems in the Datadog
role (Workday, Greenhouse, NetSuite, Salesforce). Adapters are deterministic
in-memory stand-ins: they hold synthetic records, validate writes, and record
every outbound call in an outbox so tests can assert exactly what *would* be
sent to the vendor API. A real deployment swaps an adapter for one that speaks
the vendor API behind the same interface; the sync engine and agents never
touch vendor details directly.
"""

from __future__ import annotations

import copy
import re

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# Fields the compliance gate treats as personal data (GDPR).
PII_FIELDS = {"ssn", "date_of_birth", "personal_email", "home_address"}


class AdapterError(Exception):
    """Raised when an adapter refuses a read or write (validation, missing key)."""


class BaseAdapter:
    """Common interface every business-system adapter implements."""

    system = "base"

    def __init__(self, seed=None):
        self._store = {}
        self.outbox = []  # every outbound call, in order, for audit/tests
        for record in seed or []:
            self._store[record["id"]] = copy.deepcopy(record)

    def _record_call(self, action, payload):
        self.outbox.append({"system": self.system, "action": action, **payload})

    def get(self, record_id):
        record = self._store.get(record_id)
        if record is None:
            raise AdapterError(f"{self.system}: no record {record_id}")
        self._record_call("get", {"id": record_id})
        return copy.deepcopy(record)

    def search(self, **filters):
        found = []
        for record in self._store.values():
            if all(record.get(k) == v for k, v in filters.items()):
                found.append(copy.deepcopy(record))
        self._record_call("search", {"filters": filters, "count": len(found)})
        return found

    def create(self, record):
        record = copy.deepcopy(record)
        if not record.get("id"):
            raise AdapterError(f"{self.system}: create needs an id")
        if record["id"] in self._store:
            raise AdapterError(f"{self.system}: {record['id']} already exists")
        self._validate(record)
        self._store[record["id"]] = record
        self._record_call("create", {"id": record["id"]})
        return copy.deepcopy(record)

    def update(self, record_id, changes):
        record = self._store.get(record_id)
        if record is None:
            raise AdapterError(f"{self.system}: no record {record_id}")
        merged = {**record, **copy.deepcopy(changes)}
        self._validate(merged)
        self._store[record_id] = merged
        self._record_call("update", {"id": record_id, "changes": sorted(changes)})
        return copy.deepcopy(merged)

    def count(self):
        return len(self._store)

    def _validate(self, record):
        return None


class WorkdayAdapter(BaseAdapter):
    """HR system of record: employees, job, manager, cost centre, status."""

    system = "workday"

    def _validate(self, record):
        if "work_email" in record and not EMAIL_RE.match(record["work_email"]):
            raise AdapterError("workday: bad work_email")
        if record.get("status") not in (None, "active", "on-leave", "terminated"):
            raise AdapterError("workday: bad status")


class GreenhouseAdapter(BaseAdapter):
    """Recruiting system: candidates, requisitions, offer stage."""

    system = "greenhouse"

    def _validate(self, record):
        if record.get("stage") not in (
            None, "application", "screen", "interview", "offer", "hired", "rejected",
        ):
            raise AdapterError("greenhouse: bad stage")


class NetSuiteAdapter(BaseAdapter):
    """Finance system: customers, invoices, amounts, currency."""

    system = "netsuite"

    def _validate(self, record):
        amount = record.get("amount")
        if amount is not None and (not isinstance(amount, (int, float)) or amount < 0):
            raise AdapterError("netsuite: amount must be a non-negative number")


class SalesforceAdapter(BaseAdapter):
    """GTM system: accounts, contacts, opportunities."""

    system = "salesforce"

    def _validate(self, record):
        if record.get("stage") not in (
            None, "prospecting", "qualification", "proposal", "negotiation",
            "closed-won", "closed-lost",
        ):
            raise AdapterError("salesforce: bad opportunity stage")


ADAPTERS = {
    "workday": WorkdayAdapter,
    "greenhouse": GreenhouseAdapter,
    "netsuite": NetSuiteAdapter,
    "salesforce": SalesforceAdapter,
}

SEED = {
    "workday": [
        {"id": "E1001", "name": "Ana Ruiz", "work_email": "ana.ruiz@example.com",
         "job": "Senior Automation Engineer", "manager": "E1000",
         "cost_centre": "ENG-SEC", "status": "active"},
        {"id": "E1000", "name": "Priya Nair", "work_email": "priya.nair@example.com",
         "job": "Director, Enterprise Automation", "manager": None,
         "cost_centre": "ENG-SEC", "status": "active"},
    ],
    "greenhouse": [
        {"id": "C2001", "name": "Jordan Lee", "email": "jordan.lee@example.com",
         "requisition_id": "R22528", "stage": "offer", "job": "Senior Automation Engineer"},
        {"id": "C2002", "name": "Sam Ortiz", "email": "sam.ortiz@example.com",
         "requisition_id": "R22528", "stage": "interview", "job": "Senior Automation Engineer"},
    ],
    "netsuite": [
        {"id": "INV-3001", "customer": "ACME Corp", "amount": 42000.0,
         "currency": "USD", "status": "open", "due_days": 30},
        {"id": "INV-3002", "customer": "Beta LLC", "amount": 8500.0,
         "currency": "USD", "status": "open", "due_days": 15},
    ],
    "salesforce": [
        {"id": "OPP-4001", "account": "ACME Corp", "amount": 42000.0,
         "stage": "negotiation", "owner": "E1001"},
        {"id": "OPP-4002", "account": "Beta LLC", "amount": 8500.0,
         "stage": "proposal", "owner": "E1001"},
    ],
}


def build_registry(seed=None):
    """Build one adapter per system, seeded with synthetic records."""
    seed = seed or SEED
    return {name: cls(seed.get(name, [])) for name, cls in ADAPTERS.items()}


def pii_fields(record):
    """Return the PII field names present in a record (GDPR minimisation)."""
    return sorted(set(record) & PII_FIELDS)
