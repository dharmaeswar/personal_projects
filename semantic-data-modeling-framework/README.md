# Semantic Data Modeling Framework (SDMF)

A declarative semantic data modeling framework in the style of CrowdStrike's
SDMF Core: a principal data model, a metadata catalog, and a query language
specification, with developer tools for data modeling, transformation, and
code generation.

Built for the CrowdStrike **Senior Software Engineer, SDMF** role
(Req R30944, Austin, TX / New York, NY, hybrid).

## What it does

- **Declarative DSL** (`sdmf/dsl.py`) — declare entities, typed fields,
  enums, and references in a small text language with line-numbered errors.
- **Type system** (`sdmf/typesystem.py`) — closed field types
  (string/int/float/bool/datetime/enum/ref); record validation against the
  model, including enum membership and required-field checks.
- **Metadata catalog** (`sdmf/catalog.py`) — register models; look up
  entities by model, owner, or source system; lineage strings per entity.
- **Verification** (`sdmf/verify.py`) — duplicate fields, missing primary
  keys, dangling references, reserved names, unowned entities. Errors block
  code generation; warnings do not.
- **Code generation** (`sdmf/codegen.py`) — deterministic PostgreSQL DDL
  (foreign keys, enum `CHECK` constraints, `NOT NULL`) and Python
  dataclasses (`Literal` enums, `Optional` for nullable fields) from a
  verified model. Generation refuses unverified models.
- **Query language** (`sdmf/query.py`) — `SELECT ... FROM ... WHERE ...`
  checked against the model (fields must exist, literals must match the
  field type) and compiled to parameterised SQL.
- **CLI** (`sdmf/cli.py`) — `validate`, `codegen`, `query`, `catalog`.

## Run it

```bash
python -m pytest tests/ -q
python run_demo.py
python -m sdmf.cli validate demo_model.sdmf
python -m sdmf.cli codegen demo_model.sdmf --sql demo_schema.sql --py demo_models.py
python -m sdmf.cli query demo_model.sdmf "SELECT detection_id, severity FROM Detection WHERE severity = 'critical'"
```

## Honest limits

Everything is in-process and local: no real database, no distributed query
service, no production compiler. The DSL is deliberately small (no joins,
no aggregations, no migrations), the generators cover PostgreSQL and Python
only, and the framework is written in Python — the role asks for
production-quality Go and Python, and this project does not claim Go
experience. It demonstrates the modeling, verification, catalog, and code
generation design at the core of the role.
