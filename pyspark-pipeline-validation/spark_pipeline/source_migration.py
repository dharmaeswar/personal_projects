"""Multi-source migration into an AWS lakehouse target, with DQ audits.

Added Dec 16, 2026 for a Data Engineer role (Databricks/Spark pipelines;
migrate/integrate SQL Server, PostgreSQL, Redshift, DB2 and MySQL sources
into AWS with PySpark/SQL; schema/data-model design; CI/CD; Agile code
reviews; data-quality root cause, validation frameworks, automated audits).

Honest scope: synthetic extracts only, pure Python standard library. No
SQL Server/PostgreSQL/Redshift/DB2/MySQL server, no AWS account, no
Databricks/Spark cluster and no Erwin tool is used or claimed. Each step
names the production equivalent it mirrors:

- ``TYPE_MAP``           -> per-dialect cast rules a PySpark migration job
                            applies when landing each source in S3/Parquet.
- ``SchemaModel``        -> the entity/attribute/key/relationship model a
                            data modeler maintains (e.g. in Erwin); here it
                            is code that renders target warehouse DDL.
- ``elt_batch_load``     -> ELT: land raw, then transform in the target.
- ``replicate_since``    -> watermark-based replication of changed rows.
- ``audit_migration``    -> automated data-quality audit: row counts, null
                            and duplicate keys, cast failures, source vs
                            target reconciliation, grouped by root cause.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

# Source dialect type -> (target lakehouse type, caster name)
TYPE_MAP: dict[str, dict[str, tuple[str, str]]] = {
    "sqlserver": {
        "int": ("bigint", "int"), "nvarchar": ("string", "str"),
        "datetime2": ("timestamp", "str"), "decimal": ("decimal(18,2)", "decimal"),
        "bit": ("boolean", "bool"),
    },
    "postgresql": {
        "integer": ("bigint", "int"), "text": ("string", "str"),
        "timestamp": ("timestamp", "str"), "numeric": ("decimal(18,2)", "decimal"),
        "boolean": ("boolean", "bool"),
    },
    "redshift": {
        "int": ("bigint", "int"), "varchar": ("string", "str"),
        "timestamp": ("timestamp", "str"), "decimal": ("decimal(18,2)", "decimal"),
        "bool": ("boolean", "bool"),
    },
    "db2": {
        "integer": ("bigint", "int"), "varchar": ("string", "str"),
        "timestamp": ("timestamp", "str"), "decimal": ("decimal(18,2)", "decimal"),
        "smallint": ("boolean", "bool"),
    },
    "mysql": {
        "int": ("bigint", "int"), "varchar": ("string", "str"),
        "datetime": ("timestamp", "str"), "decimal": ("decimal(18,2)", "decimal"),
        "tinyint": ("boolean", "bool"),
    },
}

SOURCES = tuple(TYPE_MAP)


def cast_value(raw, caster: str):
    """Cast one raw extract value; raises ValueError on a bad value."""
    if raw is None or raw == "":
        return None
    if caster == "int":
        return int(raw)
    if caster == "decimal":
        try:
            return Decimal(str(raw))
        except InvalidOperation as exc:
            raise ValueError(f"bad decimal {raw!r}") from exc
    if caster == "bool":
        if isinstance(raw, bool):
            return raw
        if str(raw).lower() in ("1", "true", "t", "y"):
            return True
        if str(raw).lower() in ("0", "false", "f", "n"):
            return False
        raise ValueError(f"bad boolean {raw!r}")
    return str(raw)


@dataclass
class Column:
    name: str
    source_type: str
    nullable: bool = True
    primary_key: bool = False


@dataclass
class SchemaModel:
    """Entity model for one migrated table; renders target DDL."""

    entity: str
    source_system: str
    columns: list[Column]
    relationships: list[str] = field(default_factory=list)

    def target_columns(self) -> list[tuple[str, str, bool, bool]]:
        mapping = TYPE_MAP[self.source_system]
        out = []
        for col in self.columns:
            if col.source_type not in mapping:
                raise ValueError(
                    f"unmapped type {col.source_type!r} for {self.source_system}")
            out.append((col.name, mapping[col.source_type][0],
                        col.nullable, col.primary_key))
        return out

    def render_ddl(self, schema: str = "curated") -> str:
        lines = []
        for name, dtype, nullable, pk in self.target_columns():
            suffix = " PRIMARY KEY" if pk else ("" if nullable else " NOT NULL")
            lines.append(f"    {name} {dtype}{suffix}")
        body = ",\n".join(lines)
        return f"CREATE TABLE {schema}.{self.entity} (\n{body}\n);"


def elt_batch_load(model: SchemaModel, raw_rows: list[dict]) -> dict:
    """Land raw rows, cast to target types, quarantine cast failures.

    Returns {"loaded": [...], "quarantine": [{row, column, reason}, ...]}.
    A row with any cast failure is quarantined whole, never half-loaded.
    """
    mapping = TYPE_MAP[model.source_system]
    loaded, quarantine = [], []
    for row in raw_rows:
        casted, failures = {}, []
        for col in model.columns:
            caster = mapping[col.source_type][1]
            try:
                casted[col.name] = cast_value(row.get(col.name), caster)
            except (ValueError, TypeError) as exc:
                failures.append({"column": col.name, "reason": str(exc)})
        if failures:
            quarantine.append({"row": row, "failures": failures})
        else:
            loaded.append(casted)
    return {"loaded": loaded, "quarantine": quarantine}


def replicate_since(rows: list[dict], watermark: str,
                    ts_col: str = "updated_at") -> tuple[list[dict], str]:
    """Watermark replication: rows changed after ``watermark`` + new mark."""
    changed = [r for r in rows if str(r.get(ts_col, "")) > watermark]
    new_mark = max([watermark] + [str(r[ts_col]) for r in changed])
    return changed, new_mark


def audit_migration(model: SchemaModel, raw_rows: list[dict],
                    load_result: dict, amount_col: str | None = None) -> dict:
    """Automated DQ audit with root-cause grouping and reconciliation."""
    loaded, quarantine = load_result["loaded"], load_result["quarantine"]
    pk_cols = [c.name for c in model.columns if c.primary_key]
    root_causes: dict[str, int] = {}
    for item in quarantine:
        for failure in item["failures"]:
            key = f"cast_failure:{failure['column']}"
            root_causes[key] = root_causes.get(key, 0) + 1

    null_keys = sum(1 for r in loaded if any(r[c] is None for c in pk_cols))
    if null_keys:
        root_causes["null_primary_key"] = null_keys
    seen, dup_keys = set(), 0
    for r in loaded:
        key = tuple(r[c] for c in pk_cols)
        if key in seen:
            dup_keys += 1
        seen.add(key)
    if dup_keys:
        root_causes["duplicate_primary_key"] = dup_keys

    reconciliation = None
    if amount_col:
        source_total = sum(
            (Decimal(str(r[amount_col])) for r in raw_rows
             if r.get(amount_col) not in (None, "")
             and _is_decimal(r[amount_col])), Decimal("0"))
        target_total = sum(
            (r[amount_col] for r in loaded if r[amount_col] is not None),
            Decimal("0"))
        quarantined_total = source_total - target_total
        reconciliation = {
            "source_total": str(source_total),
            "target_total": str(target_total),
            "quarantined_or_missing": str(quarantined_total),
            "balanced": quarantined_total == sum(
                (Decimal(str(q["row"][amount_col])) for q in quarantine
                 if _is_decimal(q["row"].get(amount_col))), Decimal("0")),
        }

    passed = not quarantine and null_keys == 0 and dup_keys == 0
    return {
        "entity": model.entity,
        "source_system": model.source_system,
        "source_rows": len(raw_rows),
        "loaded_rows": len(loaded),
        "quarantined_rows": len(quarantine),
        "null_primary_keys": null_keys,
        "duplicate_primary_keys": dup_keys,
        "root_causes": root_causes,
        "reconciliation": reconciliation,
        "status": "PASS" if passed else "FAIL",
    }


def _is_decimal(value) -> bool:
    try:
        Decimal(str(value))
        return True
    except (InvalidOperation, TypeError, ValueError):
        return False


def demo_models() -> dict[str, SchemaModel]:
    """One synthetic entity per source system, same logical shape."""
    type_names = {
        "sqlserver": ("int", "nvarchar", "decimal", "datetime2"),
        "postgresql": ("integer", "text", "numeric", "timestamp"),
        "redshift": ("int", "varchar", "decimal", "timestamp"),
        "db2": ("integer", "varchar", "decimal", "timestamp"),
        "mysql": ("int", "varchar", "decimal", "datetime"),
    }
    models = {}
    for system, (i, s, d, t) in type_names.items():
        models[system] = SchemaModel(
            entity="policy_account", source_system=system,
            columns=[
                Column("account_id", i, nullable=False, primary_key=True),
                Column("holder_name", s, nullable=False),
                Column("balance", d),
                Column("updated_at", t, nullable=False),
            ],
            relationships=["policy_account 1..n policy_transaction"],
        )
    return models


def demo_extract(system: str) -> list[dict]:
    """Seeded synthetic extract: 6 rows, 1 bad balance, 1 duplicate key."""
    return [
        {"account_id": "1", "holder_name": "Ada", "balance": "120.50",
         "updated_at": "2026-12-15T08:00:00"},
        {"account_id": "2", "holder_name": "Ben", "balance": "80.00",
         "updated_at": "2026-12-15T09:00:00"},
        {"account_id": "3", "holder_name": "Cy", "balance": "not-a-number",
         "updated_at": "2026-12-15T10:00:00"},
        {"account_id": "4", "holder_name": "Dee", "balance": "45.25",
         "updated_at": "2026-12-16T08:00:00"},
        {"account_id": "4", "holder_name": "Dee", "balance": "45.25",
         "updated_at": "2026-12-16T08:05:00"},
        {"account_id": "5", "holder_name": "Eli", "balance": "",
         "updated_at": "2026-12-16T09:00:00"},
    ]


def run_demo() -> dict:
    """Migrate every source system and audit each load."""
    report = {}
    for system, model in demo_models().items():
        raw = demo_extract(system)
        result = elt_batch_load(model, raw)
        report[system] = {
            "ddl": model.render_ddl(),
            "audit": audit_migration(model, raw, result, amount_col="balance"),
        }
    return report


if __name__ == "__main__":
    for system, entry in run_demo().items():
        audit = entry["audit"]
        print(f"{system}: source={audit['source_rows']} "
              f"loaded={audit['loaded_rows']} "
              f"quarantined={audit['quarantined_rows']} "
              f"root_causes={audit['root_causes']} status={audit['status']}")
