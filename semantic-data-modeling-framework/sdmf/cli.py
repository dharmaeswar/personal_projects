"""Developer-tool CLI for the semantic data modeling framework.

Usage:
    python -m sdmf.cli validate model.sdmf
    python -m sdmf.cli codegen model.sdmf --sql out.sql --py out.py
    python -m sdmf.cli query model.sdmf "SELECT host_id FROM Host WHERE os = 'linux'"
"""

from __future__ import annotations

import argparse
import sys

from .catalog import Catalog
from .codegen import generate_python, generate_sql
from .dsl import parse_dsl
from .query import compile_query
from .verify import verify


def _load(path: str):
    with open(path, encoding="utf-8") as fh:
        return parse_dsl(fh.read())


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="sdmf")
    sub = parser.add_subparsers(dest="command", required=True)

    p_validate = sub.add_parser("validate", help="verify a model file")
    p_validate.add_argument("model_file")

    p_codegen = sub.add_parser("codegen", help="generate SQL DDL and Python dataclasses")
    p_codegen.add_argument("model_file")
    p_codegen.add_argument("--sql", default=None)
    p_codegen.add_argument("--py", default=None)

    p_query = sub.add_parser("query", help="compile a query against the model")
    p_query.add_argument("model_file")
    p_query.add_argument("query_text")

    p_catalog = sub.add_parser("catalog", help="list the metadata catalog for a model")
    p_catalog.add_argument("model_file")

    args = parser.parse_args(argv)
    try:
        model = _load(args.model_file)
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.command == "validate":
        findings = verify(model)
        for finding in findings:
            print(finding)
        errors = [f for f in findings if f.severity == "error"]
        print(f"{len(findings)} finding(s), {len(errors)} error(s)")
        return 1 if errors else 0

    if args.command == "codegen":
        try:
            sql = generate_sql(model)
            py = generate_python(model)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        if args.sql:
            with open(args.sql, "w", encoding="utf-8") as fh:
                fh.write(sql)
        else:
            print(sql)
        if args.py:
            with open(args.py, "w", encoding="utf-8") as fh:
                fh.write(py)
        elif not args.sql:
            print(py)
        return 0

    if args.command == "query":
        try:
            compiled = compile_query(model, args.query_text)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(compiled["sql"])
        print(f"params: {compiled['params']}")
        return 0

    if args.command == "catalog":
        catalog = Catalog()
        catalog.register(model)
        for entry in catalog.entities_for_model(model.name):
            print(catalog.lineage(model.name, entry.entity_name))
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
