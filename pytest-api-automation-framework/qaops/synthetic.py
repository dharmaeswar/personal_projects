"""Seeded synthetic test-data generation and self-service provisioning.

Integration/regression suites across interconnected systems need data that
is realistic in shape, referentially consistent, and safe: no real account
numbers, names, or emails. This module generates deterministic synthetic
accounts, transactions, and dispute cases from a seed, validates the set
(unique ids, referential integrity, amount/status rules, no PII-shaped
values), and emits a provisioning manifest a test run can load and later
tear down by seed.

Stdlib only. Same seed -> same dataset, so a failing regression run can be
reproduced exactly from its manifest.
"""
from __future__ import annotations

import hashlib
import json
import random
import re
from dataclasses import asdict, dataclass

CURRENCIES = ("USD", "EUR", "GBP")
TXN_STATUSES = ("authorized", "cleared", "declined", "reversed")
CASE_STATUSES = ("open", "under_review", "resolved", "closed")
REASON_CODES = ("fraud_suspected", "duplicate_charge", "goods_not_received",
                "cancelled_subscription", "amount_mismatch")

# Values that must never appear in synthetic data (real-PII shapes).
_PAN_RE = re.compile(r"\b(?:\d[ -]?){13,19}\b")
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")


@dataclass(frozen=True)
class Account:
    account_id: str
    holder_ref: str          # synthetic reference, never a real name
    currency: str
    status: str              # active | frozen | closed


@dataclass(frozen=True)
class Transaction:
    txn_id: str
    account_id: str
    merchant_ref: str
    amount_cents: int
    currency: str
    status: str
    day_offset: int          # days before the run date; keeps data dateless


@dataclass(frozen=True)
class DisputeCase:
    case_id: str
    txn_id: str
    account_id: str
    reason_code: str
    status: str


def generate(seed: int, n_accounts: int = 20, txns_per_account: int = 10,
             dispute_rate: float = 0.1) -> dict:
    """Build a deterministic synthetic dataset. Raises on bad sizing."""
    if n_accounts <= 0 or txns_per_account <= 0:
        raise ValueError("n_accounts and txns_per_account must be positive")
    if not 0.0 <= dispute_rate <= 1.0:
        raise ValueError("dispute_rate must be within [0, 1]")
    rng = random.Random(seed)
    accounts, transactions, cases = [], [], []
    for i in range(n_accounts):
        acct = Account(
            account_id=f"acct-{seed:04d}-{i:04d}",
            holder_ref=f"holder-{rng.randrange(10**6):06d}",
            currency=rng.choice(CURRENCIES),
            status=rng.choices(("active", "frozen", "closed"),
                               weights=(85, 10, 5))[0],
        )
        accounts.append(acct)
        for j in range(txns_per_account):
            txn = Transaction(
                txn_id=f"txn-{seed:04d}-{i:04d}-{j:03d}",
                account_id=acct.account_id,
                merchant_ref=f"merchant-{rng.randrange(500):03d}",
                amount_cents=rng.randrange(100, 200_000),
                currency=acct.currency,
                status=rng.choices(TXN_STATUSES, weights=(55, 35, 7, 3))[0],
                day_offset=rng.randrange(0, 90),
            )
            transactions.append(txn)
            if txn.status == "cleared" and rng.random() < dispute_rate:
                cases.append(DisputeCase(
                    case_id=f"case-{seed:04d}-{len(cases):04d}",
                    txn_id=txn.txn_id,
                    account_id=acct.account_id,
                    reason_code=rng.choice(REASON_CODES),
                    status=rng.choice(CASE_STATUSES),
                ))
    return {"accounts": accounts, "transactions": transactions, "cases": cases}


def validate(dataset: dict) -> list[str]:
    """Return plain-language violations; empty list means provisionable."""
    problems: list[str] = []
    accounts = dataset.get("accounts", [])
    txns = dataset.get("transactions", [])
    cases = dataset.get("cases", [])
    acct_ids = [a.account_id for a in accounts]
    txn_ids = [t.txn_id for t in txns]
    if len(set(acct_ids)) != len(acct_ids):
        problems.append("duplicate account_id values")
    if len(set(txn_ids)) != len(txn_ids):
        problems.append("duplicate txn_id values")
    acct_by_id = {a.account_id: a for a in accounts}
    txn_by_id = {t.txn_id: t for t in txns}
    for t in txns:
        acct = acct_by_id.get(t.account_id)
        if acct is None:
            problems.append(f"{t.txn_id}: unknown account {t.account_id}")
            continue
        if t.currency != acct.currency:
            problems.append(f"{t.txn_id}: currency differs from its account")
        if t.amount_cents <= 0:
            problems.append(f"{t.txn_id}: amount must be positive cents")
        if t.status not in TXN_STATUSES:
            problems.append(f"{t.txn_id}: unknown status {t.status}")
    for c in cases:
        txn = txn_by_id.get(c.txn_id)
        if txn is None:
            problems.append(f"{c.case_id}: unknown transaction {c.txn_id}")
        elif txn.account_id != c.account_id:
            problems.append(f"{c.case_id}: account differs from its transaction")
        if c.reason_code not in REASON_CODES:
            problems.append(f"{c.case_id}: unknown reason {c.reason_code}")
        if c.status not in CASE_STATUSES:
            problems.append(f"{c.case_id}: unknown status {c.status}")
    blob = json.dumps({k: [asdict(r) for r in v] for k, v in dataset.items()})
    if _PAN_RE.search(blob):
        problems.append("dataset contains a card-number-shaped value")
    if _EMAIL_RE.search(blob):
        problems.append("dataset contains an email-shaped value")
    return problems


def provision(seed: int, **kwargs) -> dict:
    """Generate, validate, and return a self-service provisioning manifest.

    The manifest carries the seed and a SHA-256 of the canonical dataset so
    any environment can verify it loaded the exact set, and teardown only
    needs the seed-scoped id prefix.
    """
    dataset = generate(seed, **kwargs)
    problems = validate(dataset)
    if problems:
        raise ValueError("synthetic dataset failed validation: "
                         + "; ".join(problems))
    payload = {k: [asdict(r) for r in v] for k, v in dataset.items()}
    canonical = json.dumps(payload, sort_keys=True).encode()
    return {
        "seed": seed,
        "id_prefix": f"-{seed:04d}-",
        "counts": {k: len(v) for k, v in payload.items()},
        "sha256": hashlib.sha256(canonical).hexdigest(),
        "dataset": payload,
    }
