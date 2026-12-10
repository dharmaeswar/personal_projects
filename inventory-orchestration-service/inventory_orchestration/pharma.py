"""Pharmaceutical distribution layer (added Dec 10, 2026).

Models the lot-level rules a pharma distributor's backend enforces on top
of generic inventory orchestration:

- FEFO (first-expiry, first-out) allocation: an order draws from the
  earliest-expiring lot first, so short-dated stock ships before it expires.
- Expired or quarantined lots are never allocated.
- Cold-chain lots only allocate to orders that accept refrigerated
  handling; a mismatch is rejected, not silently shipped warm.
- Every allocation writes an audit-trail row (lot, qty, order, timestamp)
  so a recall can trace exactly which customers received a lot.
- Allocation is idempotent per order id: a retried request returns the
  original allocation instead of reserving twice (distributed-systems
  retry safety).

Persistence is real SQL (sqlite3, standard library): lots, allocations
and the audit trail are tables, FEFO ordering and expiry-risk reporting
are SQL queries. The same schema/queries port to a server RDBMS; no
production database, customer, or product is involved — synthetic data.
"""

import sqlite3
import threading
from datetime import date, timedelta


class PharmaError(ValueError):
    """Bad pharma-distribution request (unknown SKU, bad qty, cold-chain)."""


SCHEMA = """
CREATE TABLE IF NOT EXISTS lots (
    lot_id      TEXT PRIMARY KEY,
    sku         TEXT NOT NULL,
    qty_on_hand INTEGER NOT NULL CHECK (qty_on_hand >= 0),
    expiry      TEXT NOT NULL,               -- ISO date YYYY-MM-DD
    cold_chain  INTEGER NOT NULL DEFAULT 0,  -- 1 = refrigerated handling
    quarantined INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS allocations (
    order_id TEXT NOT NULL,
    lot_id   TEXT NOT NULL REFERENCES lots(lot_id),
    qty      INTEGER NOT NULL CHECK (qty > 0),
    PRIMARY KEY (order_id, lot_id)
);
CREATE TABLE IF NOT EXISTS audit_trail (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id TEXT NOT NULL,
    lot_id   TEXT NOT NULL,
    qty      INTEGER NOT NULL,
    action   TEXT NOT NULL,
    at       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_lots_sku_expiry ON lots(sku, expiry);
"""


class PharmaDistributor:
    def __init__(self, db_path=":memory:", today=None):
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        self._today = today or date.today()
        with self._lock:
            self._conn.executescript(SCHEMA)
            self._conn.commit()

    # -- receiving -------------------------------------------------------
    def receive_lot(self, lot_id, sku, qty, expiry, cold_chain=False,
                    quarantined=False):
        if qty <= 0:
            raise PharmaError("lot quantity must be positive")
        expiry_date = date.fromisoformat(expiry)  # ValueError on bad date
        with self._lock:
            self._conn.execute(
                "INSERT INTO lots VALUES (?,?,?,?,?,?)",
                (lot_id, sku, qty, expiry_date.isoformat(),
                 int(cold_chain), int(quarantined)))
            self._conn.commit()
        return lot_id

    # -- allocation ------------------------------------------------------
    def allocate_order(self, order_id, sku, qty, refrigerated=False):
        """FEFO-allocate `qty` of `sku`; returns [{lot_id, qty, expiry}].

        Partial allocation is returned (with the shortfall visible via
        sum(qty) < requested) rather than failing the whole order.
        Repeating the same order_id returns the original allocation.
        """
        if qty <= 0:
            raise PharmaError("order quantity must be positive")
        with self._lock:
            existing = self._conn.execute(
                "SELECT a.lot_id, a.qty, l.expiry FROM allocations a "
                "JOIN lots l ON l.lot_id = a.lot_id "
                "WHERE a.order_id = ? ORDER BY l.expiry", (order_id,)
            ).fetchall()
            if existing:
                return [dict(r) for r in existing]

            # FEFO in SQL: earliest expiry first; expired/quarantined out.
            lots = self._conn.execute(
                "SELECT lot_id, qty_on_hand, expiry, cold_chain FROM lots "
                "WHERE sku = ? AND qty_on_hand > 0 AND quarantined = 0 "
                "AND expiry >= ? ORDER BY expiry ASC, lot_id ASC",
                (sku, self._today.isoformat())).fetchall()
            if not lots:
                raise PharmaError(f"no allocatable lots for SKU {sku!r}")
            if any(r["cold_chain"] for r in lots) and not refrigerated:
                # Only reject when FEFO would actually touch a cold lot.
                remaining, touches_cold = qty, False
                for r in lots:
                    if remaining <= 0:
                        break
                    touches_cold = touches_cold or bool(r["cold_chain"])
                    remaining -= r["qty_on_hand"]
                if touches_cold:
                    raise PharmaError(
                        "order requires refrigerated handling for "
                        "cold-chain lots")

            result, remaining = [], qty
            for r in lots:
                if remaining <= 0:
                    break
                take = min(remaining, r["qty_on_hand"])
                self._conn.execute(
                    "UPDATE lots SET qty_on_hand = qty_on_hand - ? "
                    "WHERE lot_id = ?", (take, r["lot_id"]))
                self._conn.execute(
                    "INSERT INTO allocations VALUES (?,?,?)",
                    (order_id, r["lot_id"], take))
                self._conn.execute(
                    "INSERT INTO audit_trail(order_id, lot_id, qty, action, at)"
                    " VALUES (?,?,?,?,?)",
                    (order_id, r["lot_id"], take, "ALLOCATE",
                     self._today.isoformat()))
                result.append({"lot_id": r["lot_id"], "qty": take,
                               "expiry": r["expiry"]})
                remaining -= take
            self._conn.commit()
            return result

    # -- reporting -------------------------------------------------------
    def expiry_risk(self, within_days=90):
        """Lots expiring soon with stock still on hand (SQL report)."""
        cutoff = (self._today + timedelta(days=within_days)).isoformat()
        with self._lock:
            rows = self._conn.execute(
                "SELECT lot_id, sku, qty_on_hand, expiry FROM lots "
                "WHERE qty_on_hand > 0 AND quarantined = 0 "
                "AND expiry BETWEEN ? AND ? ORDER BY expiry",
                (self._today.isoformat(), cutoff)).fetchall()
        return [dict(r) for r in rows]

    def recall_trace(self, lot_id):
        """Every order that received units from a lot (recall lookup)."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT order_id, qty, at FROM audit_trail "
                "WHERE lot_id = ? AND action = 'ALLOCATE' ORDER BY id",
                (lot_id,)).fetchall()
        return [dict(r) for r in rows]

    def on_hand(self, sku):
        with self._lock:
            row = self._conn.execute(
                "SELECT COALESCE(SUM(qty_on_hand),0) AS total FROM lots "
                "WHERE sku = ? AND quarantined = 0 AND expiry >= ?",
                (sku, self._today.isoformat())).fetchone()
        return row["total"]
