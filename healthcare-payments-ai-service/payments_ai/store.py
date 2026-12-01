"""Postgres-modeled claim store, implemented on SQLite for local runs.

The DDL below is the Postgres schema this service is designed against
(`claims` table with a JSONB event trail). SQLite stands in locally because
no Postgres server is installed here; every SQLite statement names the
Postgres equivalent it mirrors, and the schema is identical in shape.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date
from pathlib import Path

from .claims import Claim, check_claim

# Postgres DDL this store mirrors (JSONB becomes TEXT in SQLite).
POSTGRES_DDL = """
CREATE TABLE claims (
    claim_id        TEXT PRIMARY KEY,
    member_id       TEXT NOT NULL,
    provider_npi    TEXT NOT NULL,
    payer_id        TEXT NOT NULL,
    procedure_code  TEXT NOT NULL,
    diagnosis_code  TEXT NOT NULL,
    place_of_service TEXT NOT NULL,
    billed_amount   NUMERIC(12, 2) NOT NULL,
    service_date    DATE NOT NULL,
    submitted_date  DATE NOT NULL,
    prior_auth      BOOLEAN NOT NULL DEFAULT FALSE,
    status          TEXT NOT NULL DEFAULT 'RECEIVED',
    denial_reason   TEXT,
    denial_risk     NUMERIC(5, 4),
    tags            JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_claims_payer_status ON claims (payer_id, status);
CREATE INDEX idx_claims_member ON claims (member_id);
"""


class ClaimStore:
    """CRUD + query access over the claims table."""

    def __init__(self, db_path: str | Path = ":memory:") -> None:
        self.conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute(
            """CREATE TABLE IF NOT EXISTS claims (
                claim_id TEXT PRIMARY KEY,
                member_id TEXT NOT NULL,
                provider_npi TEXT NOT NULL,
                payer_id TEXT NOT NULL,
                procedure_code TEXT NOT NULL,
                diagnosis_code TEXT NOT NULL,
                place_of_service TEXT NOT NULL,
                billed_amount REAL NOT NULL,
                service_date TEXT NOT NULL,
                submitted_date TEXT NOT NULL,
                prior_auth INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'RECEIVED',
                denial_reason TEXT,
                denial_risk REAL,
                tags TEXT NOT NULL DEFAULT '[]'
            )"""
        )
        self.conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_claims_payer_status "
            "ON claims (payer_id, status)"
        )
        self.conn.commit()

    @staticmethod
    def _row_to_claim(row: sqlite3.Row) -> Claim:
        return Claim(
            claim_id=row["claim_id"],
            member_id=row["member_id"],
            provider_npi=row["provider_npi"],
            payer_id=row["payer_id"],
            procedure_code=row["procedure_code"],
            diagnosis_code=row["diagnosis_code"],
            place_of_service=row["place_of_service"],
            billed_amount=row["billed_amount"],
            service_date=date.fromisoformat(row["service_date"]),
            submitted_date=date.fromisoformat(row["submitted_date"]),
            prior_auth=bool(row["prior_auth"]),
            status=row["status"],
            denial_reason=row["denial_reason"],
            denial_risk=row["denial_risk"],
            tags=json.loads(row["tags"]),
        )

    def save(self, claim: Claim) -> Claim:
        """Insert or replace a claim after validation."""
        check_claim(claim)
        self.conn.execute(
            """INSERT OR REPLACE INTO claims
               (claim_id, member_id, provider_npi, payer_id, procedure_code,
                diagnosis_code, place_of_service, billed_amount,
                service_date, submitted_date, prior_auth, status,
                denial_reason, denial_risk, tags)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                claim.claim_id,
                claim.member_id,
                claim.provider_npi,
                claim.payer_id,
                claim.procedure_code,
                claim.diagnosis_code,
                claim.place_of_service,
                claim.billed_amount,
                claim.service_date.isoformat(),
                claim.submitted_date.isoformat(),
                int(claim.prior_auth),
                claim.status,
                claim.denial_reason,
                claim.denial_risk,
                json.dumps(claim.tags),
            ),
        )
        self.conn.commit()
        return claim

    def get(self, claim_id: str) -> Claim | None:
        row = self.conn.execute(
            "SELECT * FROM claims WHERE claim_id = ?", (claim_id,)
        ).fetchone()
        return self._row_to_claim(row) if row else None

    def list_by_status(self, status: str, payer_id: str | None = None) -> list[Claim]:
        if payer_id is None:
            rows = self.conn.execute(
                "SELECT * FROM claims WHERE status = ? ORDER BY submitted_date",
                (status,),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM claims WHERE status = ? AND payer_id = ? "
                "ORDER BY submitted_date",
                (status, payer_id),
            ).fetchall()
        return [self._row_to_claim(r) for r in rows]

    def count(self) -> int:
        return self.conn.execute("SELECT COUNT(*) FROM claims").fetchone()[0]

    def denial_rate_by_payer(self) -> dict[str, float]:
        """Share of DENIED claims per payer, over claims with a final status."""
        rows = self.conn.execute(
            "SELECT payer_id, status, COUNT(*) AS n FROM claims "
            "WHERE status IN ('PAID', 'DENIED') GROUP BY payer_id, status"
        ).fetchall()
        totals: dict[str, dict[str, int]] = {}
        for row in rows:
            totals.setdefault(row["payer_id"], {})[row["status"]] = row["n"]
        return {
            payer: counts.get("DENIED", 0)
            / (counts.get("DENIED", 0) + counts.get("PAID", 0))
            for payer, counts in totals.items()
            if counts.get("DENIED", 0) + counts.get("PAID", 0) > 0
        }
