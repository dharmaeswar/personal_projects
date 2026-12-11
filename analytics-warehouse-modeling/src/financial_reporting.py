"""Financial-reporting warehouse models for advances and repayments.

Added Dec 11, 2026 for the Pipe Technologies Data Engineer role
(Greenhouse 4531128009): warehouse models for advances, repayments,
balances, delinquency and charge-offs, with cashflow / amortization /
revenue-recognition logic, a Capital-Markets-style loan tape export,
reconciliation back to source balances, and data-quality audits.

All data is synthetic. Money is handled in integer cents internally so
schedules and tapes tie to the cent; floats only appear at the edges.
The SQL models run on SQLite locally and use plain ANSI-style
aggregation so the same shape ports to a cloud warehouse (BigQuery).
"""
from __future__ import annotations

import sqlite3
from datetime import date

CENT = 100


def _to_cents(amount: float) -> int:
    return int(round(amount * CENT))


def _to_dollars(cents: int) -> float:
    return cents / CENT


# ---------------------------------------------------------------- schedules

def amortization_schedule(principal: float, annual_rate: float,
                          term_months: int) -> list[dict]:
    """Level-payment amortization schedule, exact to the cent.

    The final payment absorbs rounding so the closing balance is 0.00
    and principal parts sum exactly to the original principal.
    """
    if principal <= 0:
        raise ValueError("principal must be positive")
    if annual_rate < 0:
        raise ValueError("annual_rate must be non-negative")
    if term_months <= 0:
        raise ValueError("term_months must be positive")
    balance = _to_cents(principal)
    monthly = annual_rate / 12.0
    if monthly == 0:
        level = balance // term_months
    else:
        raw = balance * monthly / (1 - (1 + monthly) ** -term_months)
        level = int(round(raw))
    rows = []
    for month in range(1, term_months + 1):
        interest = int(round(balance * monthly))
        if month == term_months:
            principal_paid = balance
            payment = principal_paid + interest
        else:
            payment = level
            principal_paid = payment - interest
        balance -= principal_paid
        rows.append({
            "month": month,
            "payment": _to_dollars(payment),
            "interest": _to_dollars(interest),
            "principal": _to_dollars(principal_paid),
            "balance": _to_dollars(balance),
        })
    return rows


def revenue_recognition_schedule(fee: float, term_months: int) -> list[dict]:
    """Straight-line fee revenue recognition, exact to the cent.

    The final month absorbs the rounding remainder so recognized
    revenue sums exactly to the fee.
    """
    if fee < 0:
        raise ValueError("fee must be non-negative")
    if term_months <= 0:
        raise ValueError("term_months must be positive")
    total = _to_cents(fee)
    base = total // term_months
    rows, recognized = [], 0
    for month in range(1, term_months + 1):
        amount = total - recognized if month == term_months else base
        recognized += amount
        rows.append({
            "month": month,
            "recognized": _to_dollars(amount),
            "deferred": _to_dollars(total - recognized),
        })
    return rows


# ------------------------------------------------------------------ loan tape

def delinquency_bucket(days_past_due: int) -> str:
    if days_past_due <= 0:
        return "current"
    if days_past_due <= 30:
        return "1-30"
    if days_past_due <= 60:
        return "31-60"
    if days_past_due <= 90:
        return "61-90"
    return "90+"


def build_loan_tape(advances: list[dict], repayments: list[dict],
                    as_of: date) -> list[dict]:
    """One row per advance: balance, delinquency, charge-off flag.

    Advances: advance_id, merchant_id, funded_date, due_date, amount.
    Repayments: advance_id, paid_date, amount. Only repayments on or
    before ``as_of`` count, so a tape can be rebuilt for any past date
    (historical accuracy / backfill-safe).
    """
    paid: dict[str, int] = {}
    for rep in repayments:
        if rep["paid_date"] <= as_of:
            paid[rep["advance_id"]] = (
                paid.get(rep["advance_id"], 0) + _to_cents(rep["amount"]))
    tape = []
    for adv in advances:
        funded = _to_cents(adv["amount"])
        repaid = paid.get(adv["advance_id"], 0)
        balance = funded - repaid
        overdue = balance > 0 and as_of > adv["due_date"]
        dpd = (as_of - adv["due_date"]).days if overdue else 0
        bucket = delinquency_bucket(dpd)
        tape.append({
            "advance_id": adv["advance_id"],
            "merchant_id": adv["merchant_id"],
            "funded_date": adv["funded_date"].isoformat(),
            "due_date": adv["due_date"].isoformat(),
            "funded_amount": _to_dollars(funded),
            "repaid_amount": _to_dollars(repaid),
            "outstanding_balance": _to_dollars(balance),
            "days_past_due": dpd,
            "delinquency_bucket": bucket,
            "charge_off": bucket == "90+",
        })
    return sorted(tape, key=lambda r: r["advance_id"])


def portfolio_summary(tape: list[dict]) -> dict:
    """Balances by delinquency bucket plus charge-off exposure."""
    by_bucket: dict[str, int] = {}
    charge_off = 0
    for row in tape:
        cents = _to_cents(row["outstanding_balance"])
        by_bucket[row["delinquency_bucket"]] = (
            by_bucket.get(row["delinquency_bucket"], 0) + cents)
        if row["charge_off"]:
            charge_off += cents
    return {
        "advance_count": len(tape),
        "total_outstanding": _to_dollars(sum(by_bucket.values())),
        "balance_by_bucket": {k: _to_dollars(v)
                              for k, v in sorted(by_bucket.items())},
        "charge_off_balance": _to_dollars(charge_off),
    }


def reconcile_to_source(tape: list[dict],
                        source_balances: dict[str, float]) -> dict:
    """Tape balances must tie to source-system balances, advance by advance."""
    mismatches = []
    tape_ids = set()
    for row in tape:
        tape_ids.add(row["advance_id"])
        source = source_balances.get(row["advance_id"])
        if source is None:
            mismatches.append({"advance_id": row["advance_id"],
                               "reason": "missing_in_source",
                               "tape_balance": row["outstanding_balance"]})
        elif _to_cents(source) != _to_cents(row["outstanding_balance"]):
            mismatches.append({"advance_id": row["advance_id"],
                               "reason": "balance_mismatch",
                               "tape_balance": row["outstanding_balance"],
                               "source_balance": source})
    for advance_id in sorted(set(source_balances) - tape_ids):
        mismatches.append({"advance_id": advance_id,
                           "reason": "missing_in_tape",
                           "source_balance": source_balances[advance_id]})
    return {"reconciled": not mismatches, "mismatches": mismatches}


# --------------------------------------------------------------- quality audits

def audit_advances(advances: list[dict],
                   repayments: list[dict]) -> list[dict]:
    """Data-quality audits; every finding names the row and the reason."""
    findings = []
    seen: set[str] = set()
    amounts: dict[str, int] = {}
    for adv in advances:
        aid = adv["advance_id"]
        if aid in seen:
            findings.append({"advance_id": aid, "check": "duplicate_advance"})
        seen.add(aid)
        amounts[aid] = _to_cents(adv["amount"])
        if adv["amount"] <= 0:
            findings.append({"advance_id": aid, "check": "non_positive_amount"})
        if adv["due_date"] < adv["funded_date"]:
            findings.append({"advance_id": aid, "check": "due_before_funded"})
    repaid: dict[str, int] = {}
    for rep in repayments:
        aid = rep["advance_id"]
        if aid not in amounts:
            findings.append({"advance_id": aid, "check": "orphan_repayment"})
            continue
        if rep["amount"] <= 0:
            findings.append({"advance_id": aid,
                             "check": "non_positive_repayment"})
        repaid[aid] = repaid.get(aid, 0) + _to_cents(rep["amount"])
    for aid, total in repaid.items():
        if total > amounts[aid]:
            findings.append({"advance_id": aid, "check": "over_repaid"})
    return sorted(findings, key=lambda f: (f["advance_id"], f["check"]))


# ------------------------------------------------------------------ SQL models

DDL = """
CREATE TABLE IF NOT EXISTS dim_merchant (
    merchant_id TEXT PRIMARY KEY,
    merchant_name TEXT NOT NULL,
    segment TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fact_advance (
    advance_id TEXT PRIMARY KEY,
    merchant_id TEXT NOT NULL REFERENCES dim_merchant(merchant_id),
    funded_date TEXT NOT NULL,
    due_date TEXT NOT NULL,
    funded_amount REAL NOT NULL CHECK (funded_amount > 0)
);
CREATE TABLE IF NOT EXISTS fact_repayment (
    repayment_id TEXT PRIMARY KEY,
    advance_id TEXT NOT NULL REFERENCES fact_advance(advance_id),
    paid_date TEXT NOT NULL,
    amount REAL NOT NULL CHECK (amount > 0)
);
"""

# Mart: outstanding balance and delinquency mix as of a reporting date.
# Plain aggregation + CASE bucketing; ports directly to BigQuery SQL.
MART_PORTFOLIO_SQL = """
SELECT
    CASE
        WHEN bal.balance <= 0 OR :as_of <= adv.due_date THEN 'current'
        WHEN julianday(:as_of) - julianday(adv.due_date) <= 30 THEN '1-30'
        WHEN julianday(:as_of) - julianday(adv.due_date) <= 60 THEN '31-60'
        WHEN julianday(:as_of) - julianday(adv.due_date) <= 90 THEN '61-90'
        ELSE '90+'
    END AS delinquency_bucket,
    COUNT(*) AS advance_count,
    ROUND(SUM(bal.balance), 2) AS outstanding_balance
FROM fact_advance adv
JOIN (
    SELECT a.advance_id,
           a.funded_amount - COALESCE(SUM(r.amount), 0) AS balance
    FROM fact_advance a
    LEFT JOIN fact_repayment r
      ON r.advance_id = a.advance_id AND r.paid_date <= :as_of
    GROUP BY a.advance_id, a.funded_amount
) bal ON bal.advance_id = adv.advance_id
GROUP BY delinquency_bucket
ORDER BY delinquency_bucket
"""


def load_financial_warehouse(conn: sqlite3.Connection, merchants: list[dict],
                             advances: list[dict],
                             repayments: list[dict]) -> None:
    conn.executescript(DDL)
    conn.executemany(
        "INSERT OR REPLACE INTO dim_merchant VALUES (?, ?, ?)",
        [(m["merchant_id"], m["merchant_name"], m["segment"])
         for m in merchants])
    conn.executemany(
        "INSERT OR REPLACE INTO fact_advance VALUES (?, ?, ?, ?, ?)",
        [(a["advance_id"], a["merchant_id"], a["funded_date"].isoformat(),
          a["due_date"].isoformat(), a["amount"]) for a in advances])
    conn.executemany(
        "INSERT OR REPLACE INTO fact_repayment VALUES (?, ?, ?, ?)",
        [(r["repayment_id"], r["advance_id"], r["paid_date"].isoformat(),
          r["amount"]) for r in repayments])
    conn.commit()


def mart_portfolio(conn: sqlite3.Connection, as_of: date) -> list[dict]:
    cur = conn.execute(MART_PORTFOLIO_SQL, {"as_of": as_of.isoformat()})
    return [{"delinquency_bucket": b, "advance_count": n,
             "outstanding_balance": bal} for b, n, bal in cur.fetchall()]
