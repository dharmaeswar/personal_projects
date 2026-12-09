"""FastAPI data-access service over the claims lakehouse.

This is the Flask/FastAPI-style data-access layer the role asks for: the
same gold/silver datasets the stdlib ``api.py`` serves, exposed through a
typed FastAPI app with validated query parameters, Pydantic response
models, and proper 404/503 handling. It reads the CSV mirrors the
pipeline writes under ``lakehouse/`` — it never touches raw member
identifiers beyond what the silver layer already publishes, and gold
endpoints serve plan-level aggregates only.

Endpoints (mirrors ``claims_platform/api.py``):

  GET /health
  GET /claims?plan=<plan>&diag_group=<group>&paid_band=<band>&limit=<n>&offset=<n>
  GET /claims/<claim_id>
  GET /members/<member_id>
  GET /gold/daily?service_date=YYYY-MM-DD&limit=<n>&offset=<n>
  GET /gold/monthly?service_month=YYYY-MM&limit=<n>&offset=<n>

Pagination: limit 1-500 (default 50); large datasets are served in pages,
never as one unbounded dump. Run it with ``python run_data_service.py``
(uvicorn) or import :func:`create_app` in tests with a fixture lakehouse.
"""
import os

import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_LAKEHOUSE = os.path.join(BASE, "lakehouse")

MAX_LIMIT = 500


class Claim(BaseModel):
    claim_id: str
    member_id: str
    plan: str
    diag_group: str
    service_date: str
    billed_amount: float
    paid_amount: float
    paid_band: str


class Member(BaseModel):
    member_id: str
    plan: str
    state: str
    enrolled_date: str
    age_band: str


class Page(BaseModel):
    total: int
    limit: int
    offset: int
    rows: list


def create_app(lakehouse_dir=DEFAULT_LAKEHOUSE):
    """Build the FastAPI app bound to one lakehouse directory."""
    app = FastAPI(title="Claims Data Access Service",
                  description="Read API over the Databricks claims lakehouse (synthetic data).")

    def _load(name):
        path = os.path.join(lakehouse_dir, name, "data.csv")
        if not os.path.exists(path):
            return None
        return pd.read_csv(path)

    def _page(frame, limit, offset):
        total = len(frame)
        rows = frame.iloc[offset:offset + limit].to_dict(orient="records")
        return {"total": int(total), "limit": limit, "offset": offset, "rows": rows}

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/claims", response_model=Page)
    def list_claims(plan: str | None = None,
                    diag_group: str | None = None,
                    paid_band: str | None = None,
                    limit: int = Query(50, ge=1, le=MAX_LIMIT),
                    offset: int = Query(0, ge=0)):
        silver = _load("silver/claims")
        if silver is None:
            raise HTTPException(503, "silver layer not built; run run_pipeline.py first")
        frame = silver
        if plan is not None:
            frame = frame[frame["plan"] == plan]
        if diag_group is not None:
            frame = frame[frame["diag_group"] == diag_group]
        if paid_band is not None:
            frame = frame[frame["paid_band"] == paid_band]
        return _page(frame, limit, offset)

    @app.get("/claims/{claim_id}")
    def get_claim(claim_id: str):
        silver = _load("silver/claims")
        if silver is None:
            raise HTTPException(503, "silver layer not built")
        hit = silver[silver["claim_id"] == claim_id]
        if hit.empty:
            raise HTTPException(404, "claim not found")
        return {k: (v.item() if hasattr(v, "item") else v)
                for k, v in hit.iloc[0].items()}

    @app.get("/members/{member_id}")
    def get_member(member_id: str):
        silver = _load("silver/claims")
        if silver is None:
            raise HTTPException(503, "silver layer not built")
        cols = ["member_id", "plan", "state", "enrolled_date", "age_band"]
        members = silver.drop_duplicates("member_id")[cols]
        hit = members[members["member_id"] == member_id]
        if hit.empty:
            raise HTTPException(404, "member not found")
        return {k: (v.item() if hasattr(v, "item") else v)
                for k, v in hit.iloc[0].items()}

    @app.get("/gold/daily", response_model=Page)
    def gold_daily(service_date: str | None = None,
                   limit: int = Query(50, ge=1, le=MAX_LIMIT),
                   offset: int = Query(0, ge=0)):
        gold = _load("gold/daily")
        if gold is None:
            raise HTTPException(503, "gold layer not built")
        if service_date is not None:
            gold = gold[gold["service_date"] == service_date]
        return _page(gold, limit, offset)

    @app.get("/gold/monthly", response_model=Page)
    def gold_monthly(service_month: str | None = None,
                     limit: int = Query(50, ge=1, le=MAX_LIMIT),
                     offset: int = Query(0, ge=0)):
        gold = _load("gold/monthly")
        if gold is None:
            raise HTTPException(503, "gold layer not built")
        if service_month is not None:
            gold = gold[gold["service_month"] == service_month]
        return _page(gold, limit, offset)

    return app


# Default app for `uvicorn claims_platform.data_service:app`.
app = create_app()
