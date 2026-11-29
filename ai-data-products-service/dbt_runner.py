"""dbt-style runner: build the models in order and run the schema tests.

Reads the SQL in models/ (staging -> intermediate -> mart), executes each
against a local SQLite database (annuity_mart.db), then runs the tests from
models/schema.yml the way `dbt build` would: unique, not_null, and
accepted_values. Exits non-zero if any test fails.
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "annuity_mart.db"

# (model name, sql file) in dependency order.
MODELS = [
    ("stg_annuity_contracts", ROOT / "models/staging/stg_annuity_contracts.sql"),
    ("int_contract_terms", ROOT / "models/intermediate/int_contract_terms.sql"),
    ("mart_annuity_data_product", ROOT / "models/marts/mart_annuity_data_product.sql"),
]

# (model, column, test, allowed values or None) — mirrors models/schema.yml.
TESTS = [
    ("stg_annuity_contracts", "contract_id", "unique", None),
    ("stg_annuity_contracts", "contract_id", "not_null", None),
    ("stg_annuity_contracts", "premium_usd", "not_null", None),
    ("stg_annuity_contracts", "account_value_usd", "not_null", None),
    ("stg_annuity_contracts", "product_type", "accepted_values",
     ["fixed_annuity", "variable_annuity", "indexed_annuity"]),
    ("int_contract_terms", "contract_id", "unique", None),
    ("int_contract_terms", "contract_id", "not_null", None),
    ("int_contract_terms", "value_band_check", "accepted_values", ["pass", "fail"]),
    ("mart_annuity_data_product", "contract_id", "unique", None),
    ("mart_annuity_data_product", "contract_id", "not_null", None),
    ("mart_annuity_data_product", "status", "accepted_values",
     ["active", "matured"]),
    ("mart_annuity_data_product", "surrender_charge_pct", "not_null", None),
]


def _seed_raw(conn: sqlite3.Connection) -> int:
    """Load the synthetic seed rows into the raw staging source table."""
    sys.path.insert(0, str(ROOT))
    from app.store import seed_rows  # noqa: E402

    rows = seed_rows()
    conn.execute("DROP TABLE IF EXISTS raw_annuity_contracts")
    conn.execute(
        """CREATE TABLE raw_annuity_contracts (
            contract_id TEXT, holder_name TEXT, product_type TEXT,
            issue_date TEXT, premium_usd REAL, account_value_usd REAL,
            surrender_charge_pct REAL, status TEXT, source_system TEXT,
            effective_date TEXT)"""
    )
    conn.executemany(
        """INSERT INTO raw_annuity_contracts VALUES
        (:contract_id, :holder_name, :product_type, :issue_date,
         :premium_usd, :account_value_usd, :surrender_charge_pct,
         :status, :source_system, :effective_date)""",
        rows,
    )
    return len(rows)


def build(db_path: Path = DB_PATH) -> dict:
    """Build every model; return {model: row count}."""
    if db_path.exists():
        db_path.unlink()
    counts: dict[str, int] = {}
    with sqlite3.connect(db_path) as conn:
        _seed_raw(conn)
        for name, sql_path in MODELS:
            sql = sql_path.read_text()
            conn.execute(f"DROP TABLE IF EXISTS {name}")
            conn.execute(f"CREATE TABLE {name} AS {sql}")
            counts[name] = conn.execute(
                f"SELECT COUNT(*) FROM {name}"
            ).fetchone()[0]
            print(f"built {name}: {counts[name]} rows")
    return counts


def run_tests(db_path: Path = DB_PATH) -> list[tuple[str, str, str, bool, int]]:
    """Run the schema.yml tests; return (model, column, test, passed, failures)."""
    results = []
    with sqlite3.connect(db_path) as conn:
        for model, column, test, allowed in TESTS:
            if test == "unique":
                sql = (
                    f"SELECT COUNT(*) FROM (SELECT {column} FROM {model} "
                    f"GROUP BY {column} HAVING COUNT(*) > 1)"
                )
            elif test == "not_null":
                sql = f"SELECT COUNT(*) FROM {model} WHERE {column} IS NULL"
            elif test == "accepted_values":
                placeholders = ",".join("?" for _ in allowed)
                sql = (
                    f"SELECT COUNT(*) FROM {model} "
                    f"WHERE {column} NOT IN ({placeholders})"
                )
                failures = conn.execute(sql, allowed).fetchone()[0]
                results.append((model, column, test, failures == 0, failures))
                continue
            else:  # pragma: no cover
                raise ValueError(f"unknown test {test}")
            failures = conn.execute(sql).fetchone()[0]
            results.append((model, column, test, failures == 0, failures))
    return results


def main() -> int:
    print("building models...")
    counts = build()
    print("running tests...")
    results = run_tests()
    failed = 0
    for model, column, test, passed, failures in results:
        status = "PASS" if passed else "FAIL"
        if not passed:
            failed += 1
        print(f"  [{status}] {model}.{column} {test} (failures={failures})")
    mart_rows = counts["mart_annuity_data_product"]
    print(f"mart rows: {mart_rows} (1 cancelled contract excluded as exception)")
    if failed:
        print(f"{failed} test(s) failed")
        return 1
    print(f"all {len(results)} tests passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
