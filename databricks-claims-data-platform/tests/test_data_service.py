"""Tests for the FastAPI data-access service (claims_platform/data_service)."""
import os

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from claims_platform.data_service import create_app


@pytest.fixture()
def lakehouse(tmp_path):
    """A small fixture lakehouse with the same CSV mirrors the pipeline writes."""
    silver = pd.DataFrame([
        {"claim_id": "C00001", "member_id": "M0001", "plan": "Medicaid",
         "diag_group": "Cardiology", "service_date": "2026-10-05",
         "billed_amount": 1200.0, "paid_amount": 950.0, "paid_band": "high",
         "state": "NY", "enrolled_date": "2026-01-01", "age_band": "18-34"},
        {"claim_id": "C00002", "member_id": "M0002", "plan": "Medicare",
         "diag_group": "Oncology", "service_date": "2026-10-06",
         "billed_amount": 800.0, "paid_amount": 600.0, "paid_band": "medium",
         "state": "AZ", "enrolled_date": "2026-02-01", "age_band": "35-54"},
        {"claim_id": "C00003", "member_id": "M0001", "plan": "Medicaid",
         "diag_group": "Cardiology", "service_date": "2026-10-07",
         "billed_amount": 300.0, "paid_amount": 250.0, "paid_band": "low",
         "state": "NY", "enrolled_date": "2026-01-01", "age_band": "18-34"},
    ])
    daily = pd.DataFrame([
        {"service_date": "2026-10-05", "plan": "Medicaid", "total_paid": 950.0,
         "claim_count": 1},
        {"service_date": "2026-10-06", "plan": "Medicare", "total_paid": 600.0,
         "claim_count": 1},
    ])
    monthly = pd.DataFrame([
        {"service_month": "2026-10", "plan": "Medicaid", "diag_group": "Cardiology",
         "total_paid": 1200.0, "claim_count": 2},
    ])
    for name, frame in [("silver/claims", silver), ("gold/daily", daily),
                        ("gold/monthly", monthly)]:
        folder = tmp_path / name
        folder.mkdir(parents=True)
        frame.to_csv(folder / "data.csv", index=False)
    return str(tmp_path)


@pytest.fixture()
def client(lakehouse):
    return TestClient(create_app(lakehouse))


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_list_claims_pagination_and_filters(client):
    body = client.get("/claims").json()
    assert body["total"] == 3 and len(body["rows"]) == 3
    body = client.get("/claims?limit=2&offset=1").json()
    assert body["limit"] == 2 and body["offset"] == 1 and len(body["rows"]) == 2
    body = client.get("/claims?plan=Medicaid").json()
    assert body["total"] == 2
    body = client.get("/claims?diag_group=Oncology").json()
    assert body["total"] == 1 and body["rows"][0]["claim_id"] == "C00002"


def test_limit_validation(client):
    assert client.get("/claims?limit=0").status_code == 422
    assert client.get("/claims?limit=501").status_code == 422


def test_get_claim_and_member(client):
    assert client.get("/claims/C00001").json()["paid_amount"] == 950.0
    assert client.get("/claims/C99999").status_code == 404
    member = client.get("/members/M0001").json()
    assert member["plan"] == "Medicaid" and member["state"] == "NY"
    assert client.get("/members/M9999").status_code == 404


def test_gold_endpoints(client):
    body = client.get("/gold/daily?service_date=2026-10-05").json()
    assert body["total"] == 1 and body["rows"][0]["total_paid"] == 950.0
    body = client.get("/gold/monthly?service_month=2026-10").json()
    assert body["total"] == 1 and body["rows"][0]["claim_count"] == 2


def test_missing_layer_is_503(tmp_path):
    client = TestClient(create_app(str(tmp_path)))
    assert client.get("/claims").status_code == 503
    assert client.get("/gold/daily").status_code == 503
