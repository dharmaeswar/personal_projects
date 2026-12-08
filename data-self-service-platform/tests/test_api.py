"""End-to-end API tests: upload -> suggest -> apply -> transform -> validate."""

from fastapi.testclient import TestClient

from selfservice.app import app

client = TestClient(app)

CSV = """cust_id,full_name,email_address,zip,plan,premium
C001,Ada Lovelace,ada@example.com,14201,GOLD,120.50
C002,Grace Hopper,grace@example.com,75201,SILVER,95.00
C003,Alan Turing,bad-email,ABC,BRONZE,80.00
"""


def test_full_flow():
    # Upload
    r = client.post("/datasets", json={"name": "client_onboarding.csv", "csv_text": CSV})
    assert r.status_code == 200, r.text
    dataset_id = r.json()["dataset_id"]
    assert r.json()["rows"] == 3

    # Suggest mappings (guardrailed)
    r = client.post(f"/datasets/{dataset_id}/suggest-mappings")
    assert r.status_code == 200
    by_source = {s["source_field"]: s for s in r.json()}
    assert by_source["cust_id"]["target_field"] == "client_id"
    assert by_source["cust_id"]["auto_applied"] is True
    assert by_source["email_address"]["auto_applied"] is False  # PII: review required

    # Apply the accepted mappings
    decisions = [{"source_field": s, "target_field": t, "accepted": True}
                 for s, t in [("cust_id", "client_id"), ("full_name", "client_name"),
                              ("email_address", "email"), ("zip", "postal_code"),
                              ("plan", "plan_code"), ("premium", "premium_amount")]]
    r = client.post(f"/datasets/{dataset_id}/apply-mappings",
                    json={"dataset_id": dataset_id, "decisions": decisions})
    assert r.status_code == 200
    assert len(r.json()) == 6

    # Transform: add a tier column from premium
    r = client.post(f"/datasets/{dataset_id}/transform", json={
        "dataset_id": dataset_id,
        "rules": [{"kind": "conditional", "output_field": "tier",
                   "expression": "HIGH | STANDARD", "condition": "premium >= 100"}]})
    assert r.status_code == 200
    assert r.json()["stage"] == "transformed"

    # Validate: email pattern + required client_id + zip pattern
    r = client.post(f"/datasets/{dataset_id}/validate", json={
        "dataset_id": dataset_id,
        "rules": [
            {"target_field": "email_address",
             "pattern": r"^[^@\s]+@[^@\s]+\.[^@\s]+$", "required": True},
            {"target_field": "zip", "pattern": r"^\d{5}(-\d{4})?$"},
        ]})
    assert r.status_code == 200
    report = r.json()
    assert report["rows_checked"] == 3
    assert report["rows_quarantined"] == 1  # only the bad-email / bad-zip row
    assert report["rows_passed"] == 2

    # Quarantine opened an incident
    r = client.get("/monitoring/incidents")
    assert r.status_code == 200
    assert any(i["dataset_id"] == dataset_id for i in r.json())


def test_unknown_dataset_404s():
    assert client.get("/datasets/nope").status_code == 404
    assert client.post("/datasets/nope/suggest-mappings").status_code == 404


def test_health_and_ddl():
    assert client.get("/health").json()["status"] == "ok"
    r = client.get("/snowflake/ddl")
    assert r.status_code == 200
    assert r.json()["validation_errors"] == []
    assert "STANDARD_CLIENT_MODEL" in r.json()["ddl"]
