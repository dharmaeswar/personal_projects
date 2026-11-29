# AI Data Products Service

A FastAPI + Pydantic service that serves governed, AI-ready data products,
built for the **Lincoln Financial — Sr. Associate Data Engineer, AI Data
Products (Req 76677)** application. It covers the exact shape of that role:
data products with data contracts, dbt-style modeled marts, lineage and
provenance on every answer, and an agent-facing MCP-style tool interface —
over synthetic insurance/retirement (annuity) data.

**All data is synthetic and seeded in code.** No real company, customer, or
policy data appears anywhere. Nothing here was used in production or by any
real company. FastAPI, Pydantic, and dbt are demonstrated in this portfolio
project only — they are not claimed as production experience.

## What it does

- **Data-product API** (`app/main.py`) — async FastAPI endpoints serving the
  annuity-contracts data product: list products, list contracts, fetch one
  contract, and fetch its lineage. Every response carries a `provenance`
  block (source system, model version, as-of date) so an agent or analyst
  can trace any answer back to its source.
- **Pydantic contracts** (`app/models.py`, `app/contracts.py`) — the data
  product's schema and its data contract (owner, terms, quality rules,
  version) are Pydantic models; a contract that fails validation refuses
  to load, so a bad product can never be served.
- **dbt-style models** (`models/`) — staging → intermediate → mart SQL
  models with a `schema.yml` of tests (unique, not-null, accepted values).
  `dbt_runner.py` runs the models in dependency order against SQLite and
  runs the tests, the way `dbt build` would. One staged row (a cancelled
  contract) is excluded from the mart and recorded as a lineage exception.
- **MCP-style tool interface** (`app/mcp.py`) — a JSON-RPC 2.0 endpoint
  (`POST /mcp`) implementing `initialize`, `tools/list`, and `tools/call`
  for agent-facing tools (`get_contract_summary`,
  `list_contracts_by_product`), with the same Pydantic-validated inputs
  the REST API uses.
- **Lineage & provenance** (`app/lineage.py`) — every mart row records its
  source rows, model version, and load time; the lineage endpoint returns
  the full source-to-response chain for a contract.

## How to run

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python dbt_runner.py        # build the mart and run the model tests
python run_demo.py          # end-to-end demo: build, serve checks, MCP call
uvicorn app.main:app --reload
```

Then open http://127.0.0.1:8000/docs for the interactive API docs.

## How to test

```bash
pip install -r requirements.txt
python -m pytest -q
```

27 tests: API responses and provenance, contract validation (including a
rejected bad contract), dbt model builds and tests, MCP `tools/list` /
`tools/call`, and lineage chains.

## Layout

| Path | What it is |
|---|---|
| `app/main.py` | FastAPI app and data-product endpoints |
| `app/models.py` | Pydantic schemas for contracts and responses |
| `app/contracts.py` | Data-contract loading and validation |
| `app/store.py` | Seeded synthetic data + SQLite mart access |
| `app/lineage.py` | Lineage and provenance records |
| `app/mcp.py` | JSON-RPC MCP-style tool server |
| `models/` | dbt-style staging / intermediate / mart SQL + `schema.yml` |
| `dbt_runner.py` | Runs the models in order and executes the tests |
| `contracts/` | Data-contract JSON for the annuity data product |
| `tests/` | pytest suite (API, contracts, dbt models, MCP, lineage) |
