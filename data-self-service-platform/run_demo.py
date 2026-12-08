"""Demo: upload a client file, suggest mappings, transform, validate, report.

Run from the project root:  python run_demo.py
"""

import json

from fastapi.testclient import TestClient

from selfservice.app import app
from selfservice.mapping import STANDARD_MODEL, evaluate_mappings, generate_validation_pattern

CSV = """cust_id,full_name,email_address,zip,plan,premium
C001,Ada Lovelace,ada@example.com,14201,GOLD,120.50
C002,Grace Hopper,grace@example.com,75201,SILVER,95.00
C003,Alan Turing,bad-email,ABC,BRONZE,80.00
"""

EXPERT = {
    "cust_id": "client_id",
    "full_name": "client_name",
    "email_address": "email",
    "zip": "postal_code",
    "plan": "plan_code",
    "premium": "premium_amount",
}


def main() -> None:
    client = TestClient(app)
    r = client.post("/datasets", json={"name": "client_onboarding.csv", "csv_text": CSV})
    dataset_id = r.json()["dataset_id"]
    print(f"uploaded {r.json()['rows']} rows -> {dataset_id}")

    suggestions = client.post(f"/datasets/{dataset_id}/suggest-mappings").json()
    print("\nmapping suggestions (guardrailed):")
    for s in suggestions:
        print(f"  {s['source_field']:>14} -> {str(s['target_field']):<16} "
              f"conf={s['confidence']:.2f} auto={s['auto_applied']} review={s['needs_review']}")
    from selfservice.models import MappingSuggestion
    scores = evaluate_mappings(
        [MappingSuggestion(**s) for s in suggestions], EXPERT)
    print("evaluation vs expert decisions:", scores)

    decisions = [{"source_field": s, "target_field": t, "accepted": True}
                 for s, t in EXPERT.items()]
    client.post(f"/datasets/{dataset_id}/apply-mappings",
                json={"dataset_id": dataset_id, "decisions": decisions})

    client.post(f"/datasets/{dataset_id}/transform", json={
        "dataset_id": dataset_id,
        "rules": [{"kind": "conditional", "output_field": "tier",
                   "expression": "HIGH | STANDARD", "condition": "premium >= 100"}]})

    email_pat = generate_validation_pattern(
        next(t for t in STANDARD_MODEL if t.name == "email"))
    zip_pat = generate_validation_pattern(
        next(t for t in STANDARD_MODEL if t.name == "postal_code"))
    report = client.post(f"/datasets/{dataset_id}/validate", json={
        "dataset_id": dataset_id,
        "rules": [{"target_field": "email_address", "pattern": email_pat, "required": True},
                  {"target_field": "zip", "pattern": zip_pat}]}).json()
    print(f"\nquality: {report['rows_passed']}/{report['rows_checked']} passed, "
          f"{report['rows_quarantined']} quarantined")
    for issue in report["issues"]:
        print(f"  row {issue['row']} {issue['field']}: {issue['issue']} (value={issue['value']!r})")

    incidents = client.get("/monitoring/incidents").json()
    print(f"\nopen incidents: {len(incidents)}")
    for inc in incidents:
        print(f"  {inc['incident_id']} [{inc['severity']}] {inc['title']} ({inc['status']})")

    ddl = client.get("/snowflake/ddl").json()
    print("\nSnowflake DDL validation errors:", ddl["validation_errors"])
    print(json.dumps({"dataset_id": dataset_id, "stage": "loaded"}, indent=2))


if __name__ == "__main__":
    main()
