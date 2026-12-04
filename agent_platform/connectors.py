"""Enterprise connectors: documents, databases and applications.

Each connector is a small, typed boundary over one enterprise source. The
implementations here are seeded and offline (SQLite stands in for the
PostgreSQL database; the production DDL lives in schema.sql), but the
interface is what agents and workflows call — swapping in a live source
does not change any caller.
"""
from __future__ import annotations

import sqlite3

from .tools import DOCUMENTS, HOLDINGS


class DocumentConnector:
    """Reads enterprise policy documents by id."""

    def __init__(self) -> None:
        self._docs = {doc_id: (title, text) for doc_id, title, text in DOCUMENTS}

    def list_documents(self) -> list[str]:
        return sorted(self._docs)

    def read(self, doc_id: str) -> dict[str, str]:
        try:
            title, text = self._docs[doc_id]
        except KeyError:
            raise ValueError(f"unknown document {doc_id!r}") from None
        return {"doc_id": doc_id, "title": title, "text": text}


class DatabaseConnector:
    """Holdings database. SQLite here; schema.sql is the PostgreSQL DDL."""

    def __init__(self, path: str = ":memory:") -> None:
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS holdings "
            "(ticker TEXT PRIMARY KEY, shares INTEGER, price REAL, sector TEXT)")
        for ticker, h in HOLDINGS.items():
            self._conn.execute(
                "INSERT OR REPLACE INTO holdings VALUES (?, ?, ?, ?)",
                (ticker, h["shares"], h["price"], h["sector"]))
        self._conn.commit()

    def holding(self, ticker: str) -> dict[str, object] | None:
        row = self._conn.execute(
            "SELECT ticker, shares, price, sector FROM holdings WHERE ticker = ?",
            (ticker.upper(),)).fetchone()
        if row is None:
            return None
        return {"ticker": row[0], "shares": row[1], "price": row[2], "sector": row[3]}

    def all_holdings(self) -> list[dict[str, object]]:
        rows = self._conn.execute(
            "SELECT ticker, shares, price, sector FROM holdings ORDER BY ticker").fetchall()
        return [{"ticker": r[0], "shares": r[1], "price": r[2], "sector": r[3]} for r in rows]

    def portfolio_value(self) -> float:
        row = self._conn.execute(
            "SELECT SUM(shares * price) FROM holdings").fetchone()
        return float(row[0] or 0.0)


class AppConnector:
    """Seeded stand-in for an enterprise application (client CRM)."""

    CLIENTS = {
        "C-100": {"name": "Northwind Pension", "aum": 420_000_000, "contact": "a.chen@example.com"},
        "C-101": {"name": "Harbor Endowment", "aum": 185_000_000, "contact": "b.osei@example.com"},
    }

    def client(self, client_id: str) -> dict[str, object] | None:
        return self.CLIENTS.get(client_id)

    def list_clients(self) -> list[str]:
        return sorted(self.CLIENTS)
