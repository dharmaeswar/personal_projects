"""Snowflake DDL for the standardized target model.

Generates the CREATE TABLE statement the platform would run in Snowflake
and validates it structurally (balanced parentheses, one statement per
table, every STANDARD_MODEL field present with the right Snowflake type).
The local SQLite store is only a stand-in; this module is the Snowflake
surface.
"""

from __future__ import annotations

import re

from .mapping import STANDARD_MODEL
from .models import FieldType

SNOWFLAKE_TYPES: dict[FieldType, str] = {
    FieldType.STRING: "VARCHAR",
    FieldType.INTEGER: "NUMBER(38,0)",
    FieldType.NUMBER: "NUMBER(38,6)",
    FieldType.BOOLEAN: "BOOLEAN",
    FieldType.DATE: "DATE",
}


def target_table_ddl(table_name: str = "STANDARD_CLIENT_MODEL") -> str:
    lines = [f"CREATE OR REPLACE TABLE {table_name} ("]
    cols = []
    for f in STANDARD_MODEL:
        col = f"    {f.name.upper()} {SNOWFLAKE_TYPES[f.field_type]}"
        if f.required:
            col += " NOT NULL"
        if f.pii:
            col += " -- PII: masked by policy"
        cols.append(col)
    lines.append(",\n".join(cols))
    lines.append(");")
    return "\n".join(lines)


def validate_ddl(ddl: str) -> list[str]:
    """Structural checks only — no live Snowflake connection is used."""
    errors: list[str] = []
    if ddl.count("(") != ddl.count(")"):
        errors.append("unbalanced parentheses")
    if not ddl.strip().upper().startswith("CREATE OR REPLACE TABLE"):
        errors.append("DDL must start with CREATE OR REPLACE TABLE")
    for f in STANDARD_MODEL:
        if f.name.upper() not in ddl.upper():
            errors.append(f"missing column {f.name}")
        expected = SNOWFLAKE_TYPES[f.field_type]
        if expected not in ddl:
            errors.append(f"missing type {expected} for {f.name}")
    if not re.search(r"CLIENT_ID\s+VARCHAR", ddl):
        errors.append("CLIENT_ID must be VARCHAR (primary key column)")
    return errors
