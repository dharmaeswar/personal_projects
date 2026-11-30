"""Demo: declare a telemetry model, verify it, generate code, run a query.

End-to-end pass over demo_model.sdmf: parse the DSL, verify the model,
register it in the metadata catalog, generate PostgreSQL DDL and Python
dataclasses, type-check a sample record, and compile a model-checked
query to SQL.
"""

from __future__ import annotations

import json

from sdmf import Catalog, check_record, compile_query, generate_python, generate_sql, parse_dsl, verify

DEMO_MODEL = "demo_model.sdmf"


def main() -> dict:
    with open(DEMO_MODEL, encoding="utf-8") as fh:
        model = parse_dsl(fh.read())
    findings = verify(model)
    errors = [f for f in findings if f.severity == "error"]
    print(f"model: {model.name} v{model.version} — "
          f"{len(model.entities)} entities, {len(findings)} finding(s), {len(errors)} error(s)")
    assert not errors, "demo model must verify clean"

    catalog = Catalog()
    catalog.register(model)
    for entry in catalog.entities_for_model(model.name):
        print("catalog:", catalog.lineage(model.name, entry.entity_name))

    sql = generate_sql(model)
    py = generate_python(model)
    with open("demo_schema.sql", "w", encoding="utf-8") as fh:
        fh.write(sql)
    with open("demo_models.py", "w", encoding="utf-8") as fh:
        fh.write(py)
    print(f"generated: {sql.count('CREATE TABLE')} tables, "
          f"{py.count('@dataclass')} dataclasses")

    record = {
        "detection_id": "det-001",
        "host": "host-42",
        "severity": "critical",
        "technique": "credential-dumping",
        "detected_at": "2026-11-30T10:00:00Z",
    }
    # detected_at is a string here, so the record check flags the type.
    record_errors = check_record(model, "Detection", record)
    print("record check (string datetime):", record_errors)
    assert len(record_errors) == 1

    compiled = compile_query(
        model, "SELECT detection_id, severity FROM Detection WHERE severity = 'critical'"
    )
    print("compiled query:", compiled["sql"], "params:", compiled["params"])
    assert compiled["params"] == {"severity": "critical"}

    summary = {
        "entities": len(model.entities),
        "findings": len(findings),
        "errors": len(errors),
        "tables": sql.count("CREATE TABLE"),
        "dataclasses": py.count("@dataclass"),
        "query": compiled["sql"],
    }
    with open("demo_report.json", "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=2)
    print("demo OK:", json.dumps(summary))
    return summary


if __name__ == "__main__":
    main()
