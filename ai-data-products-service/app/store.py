"""Seeded synthetic data and SQLite mart access.

The seed rows are invented annuity contracts (names, ids, amounts). The
mart is built by dbt_runner.py from the SQL models in models/; this module
only reads it back and attaches provenance.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date
from pathlib import Path

from .models import Contract

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "annuity_mart.db"

MODEL_NAME = "mart_annuity_data_product"
MODEL_VERSION = "v1.2.0"
AS_OF_DATE = date(2026, 11, 29)

# Synthetic seed data — invented contracts, no real people or policies.
SEED_CONTRACTS: list[dict] = [
    {
        "contract_id": "ANN-1001", "holder_name": "Alex Morgan",
        "product_type": "fixed_annuity", "issue_date": "2021-03-15",
        "premium_usd": 150000.0, "account_value_usd": 172400.0,
        "surrender_charge_pct": 0.0, "status": "active",
        "source_system": "policy_admin", "effective_date": "2026-11-01",
    },
    {
        "contract_id": "ANN-1002", "holder_name": "Priya Nair",
        "product_type": "variable_annuity", "issue_date": "2022-06-30",
        "premium_usd": 220000.0, "account_value_usd": 241800.0,
        "surrender_charge_pct": 2.5, "status": "active",
        "source_system": "policy_admin", "effective_date": "2026-11-01",
    },
    {
        "contract_id": "ANN-1003", "holder_name": "Jordan Lee",
        "product_type": "indexed_annuity", "issue_date": "2020-11-02",
        "premium_usd": 95000.0, "account_value_usd": 118250.0,
        "surrender_charge_pct": 0.0, "status": "active",
        "source_system": "policy_admin", "effective_date": "2026-11-01",
    },
    {
        "contract_id": "ANN-1004", "holder_name": "Sam Ortiz",
        "product_type": "fixed_annuity", "issue_date": "2023-01-20",
        "premium_usd": 180000.0, "account_value_usd": 189600.0,
        "surrender_charge_pct": 5.0, "status": "active",
        "source_system": "policy_admin", "effective_date": "2026-11-01",
    },
    {
        "contract_id": "ANN-1005", "holder_name": "Maya Chen",
        "product_type": "variable_annuity", "issue_date": "2019-08-11",
        "premium_usd": 300000.0, "account_value_usd": 342900.0,
        "surrender_charge_pct": 0.0, "status": "matured",
        "source_system": "policy_admin", "effective_date": "2026-11-01",
    },
    {
        "contract_id": "ANN-1006", "holder_name": "Chris Novak",
        "product_type": "indexed_annuity", "issue_date": "2024-02-14",
        "premium_usd": 120000.0, "account_value_usd": 126300.0,
        "surrender_charge_pct": 7.0, "status": "active",
        "source_system": "policy_admin", "effective_date": "2026-11-01",
    },
    # Cancelled contract: staged, then excluded from the mart as an exception.
    {
        "contract_id": "ANN-1007", "holder_name": "Taylor Reed",
        "product_type": "fixed_annuity", "issue_date": "2021-09-09",
        "premium_usd": 80000.0, "account_value_usd": 0.0,
        "surrender_charge_pct": 0.0, "status": "cancelled",
        "source_system": "policy_admin", "effective_date": "2026-11-01",
    },
]


def seed_rows() -> list[dict]:
    """Return the raw staged rows (all 7, including the cancelled one)."""
    return [dict(row) for row in SEED_CONTRACTS]


def load_mart() -> list[Contract]:
    """Read the built mart (active/matured contracts only) from SQLite."""
    if not DB_PATH.exists():
        raise FileNotFoundError(
            "Mart not built yet — run `python dbt_runner.py` first."
        )
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM mart_annuity_data_product ORDER BY contract_id"
        ).fetchall()
    return [Contract(**dict(row)) for row in rows]


def load_mart_or_seed() -> list[Contract]:
    """Mart if built, else the seed rows minus the cancelled exception.

    Lets the API serve correct data even before the dbt build runs, while
    the mart remains the source of truth once built.
    """
    if DB_PATH.exists():
        return load_mart()
    return [
        Contract(**row)
        for row in SEED_CONTRACTS
        if row["status"] in ("active", "matured")
    ]


def lineage_exceptions() -> list[dict]:
    """Rows excluded from the mart, with the reason — the audit trail."""
    return [
        {
            "contract_id": row["contract_id"],
            "reason": f"status={row['status']} excluded from mart",
            "source_system": row["source_system"],
        }
        for row in SEED_CONTRACTS
        if row["status"] not in ("active", "matured")
    ]


def contract_json_path() -> Path:
    return ROOT / "contracts" / "annuity_data_product.json"


def load_contract_dict() -> dict:
    return json.loads(contract_json_path().read_text())
