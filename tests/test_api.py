"""Tests for the FastAPI REST layer (clinical_agent/api.py)."""

from fastapi.testclient import TestClient

from clinical_agent.api import app

client = TestClient(app)


def test_health_ok():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ask_returns_guidance_and_tools():
    response = client.post(
        "/ask",
        json={
            "request": "When should this patient come back for diabetes follow-up?",
            "patient_id": "P-1001",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert "Guidance found" in body["answer"]
    assert "search_kb" in body["tools_used"]
    assert "get_patient_context" in body["tools_used"]
    assert body["escalated"] is False
    assert body["sent"] is False


def test_ask_urgent_held_without_approval():
    response = client.post(
        "/ask",
        json={"request": "The patient reports chest pain.", "patient_id": "P-1001"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["escalated"] is False
    assert body["pending_approval"] is True
    assert "held for clinician approval" in body["answer"]


def test_ask_urgent_escalates_with_approval():
    response = client.post(
        "/ask",
        json={
            "request": "The patient reports chest pain.",
            "patient_id": "P-1001",
            "approve": True,
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["escalated"] is True
    assert body["pending_approval"] is False


def test_ask_rejects_empty_request():
    response = client.post("/ask", json={"request": ""})
    assert response.status_code == 422


def test_kb_search_returns_ranked_hits():
    response = client.get("/kb/search", params={"q": "diabetes follow-up"})
    assert response.status_code == 200
    hits = response.json()
    assert len(hits) >= 1
    assert hits[0]["title"]
    assert hits[0]["score"] > 0
    assert hits == sorted(hits, key=lambda hit: -hit["score"])


def test_kb_search_empty_query_rejected():
    response = client.get("/kb/search", params={"q": ""})
    assert response.status_code == 422


def test_eval_endpoint_all_cases_pass():
    response = client.get("/eval")
    assert response.status_code == 200
    body = response.json()
    assert body["passed"] == body["total"]
    assert body["total"] == 6
    assert all(case["passed"] for case in body["cases"])
