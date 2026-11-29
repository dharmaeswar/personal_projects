"""SQLite store for trade operations: trades, executions, settlements,
breaks, and the append-only audit log. Plain SQL with indexes — the
working-SQL layer the posting asks for.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from decimal import Decimal
from pathlib import Path

from .automation import AuditEntry
from .models import Break, Execution, SettlementRecord, Trade

SCHEMA = """
CREATE TABLE IF NOT EXISTS trades (
    trade_id TEXT PRIMARY KEY,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    price TEXT NOT NULL,
    trade_date TEXT NOT NULL,
    venue TEXT NOT NULL,
    counterparty TEXT NOT NULL,
    currency TEXT NOT NULL,
    asset_class TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS executions (
    trade_id TEXT PRIMARY KEY,
    quantity INTEGER NOT NULL,
    price TEXT NOT NULL,
    venue TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settlements (
    trade_id TEXT PRIMARY KEY,
    quantity INTEGER NOT NULL,
    settled_date TEXT,
    status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS breaks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trade_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    severity TEXT NOT NULL,
    detail TEXT NOT NULL,
    resolved INTEGER NOT NULL DEFAULT 0,
    resolution TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    action TEXT NOT NULL,
    trade_id TEXT NOT NULL,
    detail TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_trades_date ON trades(trade_date);
CREATE INDEX IF NOT EXISTS idx_trades_symbol ON trades(symbol);
CREATE INDEX IF NOT EXISTS idx_breaks_open ON breaks(resolved, severity);
CREATE INDEX IF NOT EXISTS idx_audit_trade ON audit_log(trade_id);
"""


class TradeOpsStore:
    """A SQLite-backed store. Use as a context manager."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.conn = sqlite3.connect(self.path)
        self.conn.executescript(SCHEMA)

    def __enter__(self) -> "TradeOpsStore":
        return self

    def __exit__(self, *exc: object) -> None:
        self.conn.commit()
        self.conn.close()

    def save_trades(self, trades: list[Trade]) -> int:
        """Insert trades; duplicates are ignored (idempotent ingest)."""
        rows = [(t.trade_id, t.symbol, t.side, t.quantity, str(t.price),
                 t.trade_date.isoformat(), t.venue, t.counterparty,
                 t.currency, t.asset_class) for t in trades]
        cur = self.conn.executemany(
            "INSERT OR IGNORE INTO trades VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
        self.conn.commit()
        return cur.rowcount

    def save_executions(self, executions: list[Execution]) -> int:
        rows = [(e.trade_id, e.quantity, str(e.price), e.venue)
                for e in executions]
        cur = self.conn.executemany(
            "INSERT OR REPLACE INTO executions VALUES (?,?,?,?)", rows)
        self.conn.commit()
        return cur.rowcount

    def save_settlements(self, settlements: list[SettlementRecord]) -> int:
        rows = [(s.trade_id, s.quantity,
                 s.settled_date.isoformat() if s.settled_date else None,
                 s.status) for s in settlements]
        cur = self.conn.executemany(
            "INSERT OR REPLACE INTO settlements VALUES (?,?,?,?)", rows)
        self.conn.commit()
        return cur.rowcount

    def save_breaks(self, breaks: list[Break]) -> int:
        rows = [(b.trade_id, b.kind, b.severity, b.detail,
                 1 if b.resolved else 0, b.resolution) for b in breaks]
        cur = self.conn.executemany(
            "INSERT INTO breaks (trade_id, kind, severity, detail,"
            " resolved, resolution) VALUES (?,?,?,?,?,?)", rows)
        self.conn.commit()
        return cur.rowcount

    def save_audit(self, entries: list[AuditEntry]) -> int:
        rows = [(e.timestamp, e.action, e.trade_id, e.detail)
                for e in entries]
        cur = self.conn.executemany(
            "INSERT INTO audit_log (timestamp, action, trade_id, detail)"
            " VALUES (?,?,?,?)", rows)
        self.conn.commit()
        return cur.rowcount

    def load_trades(self) -> list[Trade]:
        rows = self.conn.execute(
            "SELECT * FROM trades ORDER BY trade_date, trade_id").fetchall()
        return [Trade(r[0], r[1], r[2], r[3], Decimal(r[4]),
                      date.fromisoformat(r[5]), r[6], r[7], r[8], r[9])
                for r in rows]

    def open_breaks(self) -> list[Break]:
        rows = self.conn.execute(
            "SELECT trade_id, kind, severity, detail FROM breaks"
            " WHERE resolved = 0 ORDER BY severity, trade_id").fetchall()
        return [Break(r[0], r[1], r[2], r[3]) for r in rows]

    def unsettled_trades(self, as_of: date) -> list[Trade]:
        """Trades past settlement date with no SETTLED record."""
        rows = self.conn.execute(
            "SELECT t.* FROM trades t LEFT JOIN settlements s"
            " ON t.trade_id = s.trade_id"
            " WHERE (s.status IS NULL OR s.status != 'SETTLED')"
            " AND t.trade_date <= ? ORDER BY t.trade_date, t.trade_id",
            (as_of.isoformat(),)).fetchall()
        return [Trade(r[0], r[1], r[2], r[3], Decimal(r[4]),
                      date.fromisoformat(r[5]), r[6], r[7], r[8], r[9])
                for r in rows]

    def breaks_by_kind(self) -> dict[str, int]:
        rows = self.conn.execute(
            "SELECT kind, COUNT(*) FROM breaks WHERE resolved = 0"
            " GROUP BY kind ORDER BY COUNT(*) DESC").fetchall()
        return {r[0]: r[1] for r in rows}
