"""Liquidity & Financing derived-data and BI analytics layer.

Added for the BlackRock Innovation & Data Analytics, Associate - Liquidity &
Financing role (R267125): the in-business data-platform work the posting
describes - proprietary derived-data transformations over securities
lending, securities financing and cash-management books, plus centralized
business-intelligence aggregates a desk can trust.

Pipeline shape (standard-library Python, synthetic seeded inputs only):

1. Ingest raw position rows (dicts, as an ETL extract would deliver them)
   and validate them: bad rows are quarantined with reasons, never loaded.
2. Derive per-position analytics: utilization, annualized revenue/rebate,
   cash drag versus a benchmark rate, and hard-to-borrow / concentration
   flags.
3. Aggregate BI-ready rollups by desk, counterparty and asset class, with
   reconciliation of rollup totals back to position-level totals.
4. Emit a Power BI / Tableau-ready flat extract (list of dicts / CSV text)
   and the equivalent SQL a warehouse load would run.

All positions, rates and fees are synthetic. No real BlackRock, lending or
client data is used.
"""

from __future__ import annotations

import csv
import io
from collections import defaultdict
from dataclasses import dataclass, field

DESKS = ("securities_lending", "securities_financing", "cash_management")
HARD_TO_BORROW_UTILIZATION = 0.80
CONCENTRATION_LIMIT = 0.40  # single counterparty share of a desk's balance


@dataclass
class Position:
    position_id: str
    desk: str
    counterparty: str
    asset_class: str
    balance: float            # lent / financed / cash balance, USD
    lendable_supply: float    # total supply available, USD (0 for cash)
    rate_bps: float           # fee / rebate / yield, bps per year
    benchmark_bps: float = 0.0  # cash benchmark rate, bps per year

    @property
    def utilization(self) -> float:
        if self.lendable_supply <= 0:
            return 0.0
        return self.balance / self.lendable_supply

    @property
    def annual_revenue(self) -> float:
        """Fee/rebate/yield income on the balance, USD per year."""
        return self.balance * self.rate_bps / 10_000.0

    @property
    def cash_drag(self) -> float:
        """Annual USD shortfall of cash yield vs benchmark (cash desk)."""
        if self.desk != "cash_management":
            return 0.0
        return self.balance * max(self.benchmark_bps - self.rate_bps, 0.0) / 10_000.0

    @property
    def hard_to_borrow(self) -> bool:
        return self.desk != "cash_management" and self.utilization >= HARD_TO_BORROW_UTILIZATION


@dataclass
class IngestResult:
    positions: list = field(default_factory=list)
    quarantine: list = field(default_factory=list)  # (row, reason)


def ingest(rows):
    """Validate raw ETL rows; quarantine bad rows with plain reasons."""
    result = IngestResult()
    seen = set()
    for row in rows:
        reason = _validate(row, seen)
        if reason:
            result.quarantine.append((row, reason))
            continue
        seen.add(row["position_id"])
        result.positions.append(Position(
            position_id=row["position_id"],
            desk=row["desk"],
            counterparty=row["counterparty"],
            asset_class=row["asset_class"],
            balance=float(row["balance"]),
            lendable_supply=float(row.get("lendable_supply", 0.0)),
            rate_bps=float(row["rate_bps"]),
            benchmark_bps=float(row.get("benchmark_bps", 0.0)),
        ))
    return result


def _validate(row, seen):
    for key in ("position_id", "desk", "counterparty", "asset_class",
                "balance", "rate_bps"):
        if key not in row or row[key] in (None, ""):
            return f"missing {key}"
    if row["position_id"] in seen:
        return "duplicate position_id"
    if row["desk"] not in DESKS:
        return f"unknown desk {row['desk']!r}"
    try:
        balance = float(row["balance"])
        supply = float(row.get("lendable_supply", 0.0))
        float(row["rate_bps"])
    except (TypeError, ValueError):
        return "non-numeric balance/supply/rate"
    if balance < 0:
        return "negative balance"
    if supply < 0:
        return "negative lendable_supply"
    if row["desk"] != "cash_management" and supply > 0 and balance > supply:
        return "balance exceeds lendable supply"
    return None


def rollup(positions, key):
    """BI aggregate by 'desk', 'counterparty' or 'asset_class'."""
    groups = defaultdict(list)
    for p in positions:
        groups[getattr(p, key)].append(p)
    out = []
    for name in sorted(groups):
        ps = groups[name]
        balance = sum(p.balance for p in ps)
        revenue = sum(p.annual_revenue for p in ps)
        out.append({
            key: name,
            "positions": len(ps),
            "balance": round(balance, 2),
            "annual_revenue": round(revenue, 2),
            "weighted_rate_bps": round(revenue / balance * 10_000, 2) if balance else 0.0,
            "cash_drag": round(sum(p.cash_drag for p in ps), 2),
            "hard_to_borrow": sum(1 for p in ps if p.hard_to_borrow),
        })
    return out


def concentration_flags(positions):
    """Flag counterparties above CONCENTRATION_LIMIT of a desk's balance."""
    flags = []
    for desk in DESKS:
        desk_positions = [p for p in positions if p.desk == desk]
        total = sum(p.balance for p in desk_positions)
        if not total:
            continue
        by_cp = defaultdict(float)
        for p in desk_positions:
            by_cp[p.counterparty] += p.balance
        for cp, bal in sorted(by_cp.items()):
            share = bal / total
            if share > CONCENTRATION_LIMIT:
                flags.append({"desk": desk, "counterparty": cp,
                              "share": round(share, 4), "balance": round(bal, 2)})
    return flags


def reconcile(positions, rollup_rows, tolerance=0.01):
    """True when rollup balance/revenue totals match position totals."""
    bal = sum(p.balance for p in positions)
    rev = sum(p.annual_revenue for p in positions)
    return (abs(sum(r["balance"] for r in rollup_rows) - bal) <= tolerance
            and abs(sum(r["annual_revenue"] for r in rollup_rows) - rev) <= tolerance)


def bi_extract(positions):
    """Flat, BI-tool-ready rows (Power BI / Tableau extract shape)."""
    return [{
        "position_id": p.position_id,
        "desk": p.desk,
        "counterparty": p.counterparty,
        "asset_class": p.asset_class,
        "balance": round(p.balance, 2),
        "utilization": round(p.utilization, 4),
        "rate_bps": p.rate_bps,
        "annual_revenue": round(p.annual_revenue, 2),
        "cash_drag": round(p.cash_drag, 2),
        "hard_to_borrow": p.hard_to_borrow,
    } for p in positions]


def extract_csv(positions):
    rows = bi_extract(positions)
    if not rows:
        return ""
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()


DERIVED_SQL = """
-- Derived L&F analytics: utilization, revenue and cash drag per position,
-- rolled up by desk for centralized BI reporting.
SELECT
    desk,
    counterparty,
    COUNT(*)                                   AS positions,
    SUM(balance)                               AS balance,
    SUM(balance * rate_bps) / 10000.0          AS annual_revenue,
    SUM(balance * rate_bps) / NULLIF(SUM(balance), 0) AS weighted_rate_bps,
    SUM(CASE WHEN desk = 'cash_management'
             THEN balance * GREATEST(benchmark_bps - rate_bps, 0) / 10000.0
             ELSE 0 END)                       AS cash_drag,
    SUM(CASE WHEN lendable_supply > 0
              AND balance / lendable_supply >= 0.80
             THEN 1 ELSE 0 END)                AS hard_to_borrow
FROM lf_positions
GROUP BY desk, counterparty
ORDER BY desk, annual_revenue DESC;
""".strip()


def demo_rows():
    """Seeded synthetic L&F book across the three desks."""
    return [
        {"position_id": "SL-1", "desk": "securities_lending", "counterparty": "CP-A",
         "asset_class": "equities", "balance": 40_000_000, "lendable_supply": 50_000_000,
         "rate_bps": 85},
        {"position_id": "SL-2", "desk": "securities_lending", "counterparty": "CP-B",
         "asset_class": "corporate_bonds", "balance": 12_000_000, "lendable_supply": 60_000_000,
         "rate_bps": 35},
        {"position_id": "SF-1", "desk": "securities_financing", "counterparty": "CP-A",
         "asset_class": "treasuries", "balance": 25_000_000, "lendable_supply": 100_000_000,
         "rate_bps": 22},
        {"position_id": "CM-1", "desk": "cash_management", "counterparty": "CP-C",
         "asset_class": "money_market", "balance": 30_000_000, "rate_bps": 410,
         "benchmark_bps": 435},
        {"position_id": "BAD-1", "desk": "securities_lending", "counterparty": "CP-D",
         "asset_class": "equities", "balance": -5, "lendable_supply": 10, "rate_bps": 10},
    ]


def summarize(rows=None):
    """End-to-end: ingest -> derive -> roll up -> reconcile -> extract."""
    ingested = ingest(demo_rows() if rows is None else rows)
    by_desk = rollup(ingested.positions, "desk")
    return {
        "loaded": len(ingested.positions),
        "quarantined": [(r.get("position_id"), why) for r, why in ingested.quarantine],
        "by_desk": by_desk,
        "by_counterparty": rollup(ingested.positions, "counterparty"),
        "concentration_flags": concentration_flags(ingested.positions),
        "reconciled": reconcile(ingested.positions, by_desk),
        "extract_rows": len(bi_extract(ingested.positions)),
    }
