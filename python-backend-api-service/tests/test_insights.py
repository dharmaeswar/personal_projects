"""Tests for the Deposits & Insights module (Chime role project update):
spending insights, savings planner, sweepstakes entries, feature flags,
plus HTTP coverage for the new /v1/insights endpoints."""

import http.client
import json
import threading

import pytest

from payments_api.app import create_server
from payments_api.insights import (
    InsightsStore,
    ValidationError,
    sweepstakes_entries_for_deposit,
    validate_goal,
    validate_transaction,
)


def _seed(store):
    """Two months of member activity: Nov deposits/spending, Dec deposits/spending."""
    rows = [
        ("m1", "deposit", 200_000, "deposit", "2026-11-03"),
        ("m1", "spending", 45_000, "groceries", "2026-11-05"),
        ("m1", "spending", 30_000, "dining", "2026-11-10"),
        ("m1", "spending", 25_000, "groceries", "2026-11-20"),
        ("m1", "deposit", 200_000, "deposit", "2026-12-02"),
        ("m1", "spending", 60_000, "groceries", "2026-12-06"),
        ("m1", "spending", 20_000, "dining", "2026-12-12"),
        ("m1", "spending", 10_000, "transport", "2026-12-15"),
    ]
    for member_id, kind, amount, category, date in rows:
        store.record_transaction(
            validate_transaction(
                {
                    "member_id": member_id,
                    "kind": kind,
                    "amount_cents": amount,
                    "category": category,
                    "posted_date": date,
                }
            )
        )


def test_spending_summary_totals_and_categories():
    store = InsightsStore()
    _seed(store)
    summary = store.spending_summary("m1", "2026-12")
    assert summary["total_spent_cents"] == 90_000
    assert summary["total_deposited_cents"] == 200_000
    assert summary["top_category"] == "groceries"
    assert summary["by_category"][0] == {
        "category": "groceries",
        "total_cents": 60_000,
        "share_pct": 66.67,
    }
    # Saved 110,000 of 200,000 deposited -> 55% savings rate.
    assert summary["savings_rate_pct"] == 55.0


def test_spending_summary_month_over_month():
    store = InsightsStore()
    _seed(store)
    summary = store.spending_summary("m1", "2026-12")
    assert summary["prior_month_spent_cents"] == 100_000
    assert summary["mom_change_pct"] == -10.0


def test_spending_summary_empty_month():
    store = InsightsStore()
    summary = store.spending_summary("nobody", "2026-12")
    assert summary["total_spent_cents"] == 0
    assert summary["total_deposited_cents"] == 0
    assert summary["savings_rate_pct"] == 0.0
    assert summary["by_category"] == []
    assert summary["top_category"] is None
    assert summary["mom_change_pct"] is None


def test_spending_summary_ignores_other_members():
    store = InsightsStore()
    _seed(store)
    store.record_transaction(
        validate_transaction(
            {
                "member_id": "m2",
                "kind": "spending",
                "amount_cents": 999_000,
                "category": "shopping",
                "posted_date": "2026-12-07",
            }
        )
    )
    assert store.spending_summary("m1", "2026-12")["total_spent_cents"] == 90_000


def test_transaction_validation_rejects_bad_inputs():
    with pytest.raises(ValidationError):
        validate_transaction({"member_id": "m1", "kind": "gift", "amount_cents": 100, "category": "other", "posted_date": "2026-12-01"})
    with pytest.raises(ValidationError):
        validate_transaction({"member_id": "m1", "kind": "spending", "amount_cents": 100, "category": "rent", "posted_date": "2026-12-01"})
    with pytest.raises(ValidationError):
        validate_transaction({"member_id": "m1", "kind": "spending", "amount_cents": 0, "category": "other", "posted_date": "2026-12-01"})
    with pytest.raises(ValidationError):
        validate_transaction({"member_id": "m1", "kind": "spending", "amount_cents": 100, "category": "other", "posted_date": "12/01/2026"})
    # Deposits do not need a spending category.
    cleaned = validate_transaction({"member_id": "m1", "kind": "deposit", "amount_cents": 5000, "posted_date": "2026-12-01"})
    assert cleaned["category"] == "deposit"


def test_planner_goal_math():
    store = InsightsStore()
    goal = store.create_goal(
        validate_goal({"member_id": "m1", "name": "Emergency fund", "target_cents": 120_000, "monthly_contribution_cents": 20_000})
    )
    assert goal.progress_pct == 0.0
    assert goal.months_to_goal == 6
    assert goal.status == "on_track"
    store.contribute(goal.id, 60_000)
    assert goal.progress_pct == 50.0
    assert goal.months_to_goal == 3
    store.contribute(goal.id, 999_000)
    assert goal.current_cents == 120_000
    assert goal.progress_pct == 100.0
    assert goal.months_to_goal == 0
    assert goal.status == "funded"


def test_planner_goal_without_contribution():
    store = InsightsStore()
    goal = store.create_goal(
        validate_goal({"member_id": "m1", "name": "Trip", "target_cents": 50_000})
    )
    assert goal.months_to_goal is None
    assert goal.status == "needs_contribution"


def test_planner_goal_validation():
    with pytest.raises(ValidationError):
        validate_goal({"member_id": "m1", "name": "  ", "target_cents": 1000})
    with pytest.raises(ValidationError):
        validate_goal({"member_id": "m1", "name": "X", "target_cents": 0})
    assert store_missing_goal() is None


def store_missing_goal():
    return InsightsStore().get_goal("goal_999")


def test_sweepstakes_entry_rules():
    assert sweepstakes_entries_for_deposit(2_499) == 0
    assert sweepstakes_entries_for_deposit(2_500) == 0  # $25 is below one $100 entry
    assert sweepstakes_entries_for_deposit(10_000) == 1
    assert sweepstakes_entries_for_deposit(250_000) == 10  # capped at 10
    store = InsightsStore()
    first = store.record_sweepstakes_deposit("m1", 600_000, "2026-12")
    assert first == {"member_id": "m1", "month": "2026-12", "entries_earned": 10, "total_entries": 10}
    second = store.record_sweepstakes_deposit("m1", 600_000, "2026-12")
    assert second["entries_earned"] == 0  # monthly cap already reached
    assert second["total_entries"] == 10
    assert store.sweepstakes_entries("m1", "2027-01")["total_entries"] == 0


def test_feature_flags_deterministic_rollout():
    store = InsightsStore()
    store.flags.set_flag("spending_insights_v2", 50)
    member = "m1"
    first = store.flags.evaluate("spending_insights_v2", member)
    assert store.flags.evaluate("spending_insights_v2", member) == first
    assert store.flags.evaluate("unknown_flag", member) is False
    store.flags.set_flag("everything", 100)
    assert store.flags.evaluate("everything", member) is True
    store.flags.set_flag("nothing", 0)
    assert store.flags.evaluate("nothing", member) is False
    with pytest.raises(ValidationError):
        store.flags.set_flag("bad", 101)


@pytest.fixture(scope="module")
def server():
    srv = create_server(port=0)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv
    srv.shutdown()
    srv.server_close()


def _request(server, method, path, body=None):
    conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
    payload = json.dumps(body) if body is not None else None
    conn.request(method, path, body=payload, headers={"Content-Type": "application/json"})
    resp = conn.getresponse()
    data = json.loads(resp.read().decode() or "{}")
    conn.close()
    return resp.status, data


def test_http_insights_end_to_end(server):
    status, txn = _request(server, "POST", "/v1/insights/transactions", {
        "member_id": "http1", "kind": "deposit", "amount_cents": 150_000, "posted_date": "2026-12-01",
    })
    assert status == 201
    assert txn["id"].startswith("txn_")
    status, _ = _request(server, "POST", "/v1/insights/transactions", {
        "member_id": "http1", "kind": "spending", "amount_cents": 40_000,
        "category": "groceries", "posted_date": "2026-12-03",
    })
    assert status == 201
    status, summary = _request(server, "GET", "/v1/insights/http1?month=2026-12")
    assert status == 200
    assert summary["total_spent_cents"] == 40_000
    assert summary["total_deposited_cents"] == 150_000
    assert summary["top_category"] == "groceries"
    status, bad = _request(server, "GET", "/v1/insights/http1")
    assert status == 400
    status, bad = _request(server, "POST", "/v1/insights/transactions", {
        "member_id": "http1", "kind": "spending", "amount_cents": 100,
        "category": "nope", "posted_date": "2026-12-03",
    })
    assert status == 400


def test_http_planner_and_sweepstakes(server):
    status, goal = _request(server, "POST", "/v1/insights/planner", {
        "member_id": "http2", "name": "New car", "target_cents": 100_000,
        "monthly_contribution_cents": 25_000,
    })
    assert status == 201
    assert goal["months_to_goal"] == 4
    gid = goal["id"]
    status, updated = _request(server, "POST", f"/v1/insights/planner/{gid}/contributions", {"amount_cents": 50_000})
    assert status == 200
    assert updated["progress_pct"] == 50.0
    status, fetched = _request(server, "GET", f"/v1/insights/planner/{gid}")
    assert status == 200
    assert fetched["current_cents"] == 50_000
    status, missing = _request(server, "GET", "/v1/insights/planner/goal_999999")
    assert status == 404
    status, entries = _request(server, "POST", "/v1/insights/sweepstakes/deposits", {
        "member_id": "http2", "amount_cents": 25_000, "month": "2026-12",
    })
    assert status == 201
    assert entries["entries_earned"] == 2
    status, total = _request(server, "GET", "/v1/insights/sweepstakes/http2?month=2026-12")
    assert status == 200
    assert total["total_entries"] == 2


def test_http_feature_flag(server):
    status, flag = _request(server, "GET", "/v1/insights/flags/planner_onboarding?member_id=anyone")
    assert status == 200
    assert flag["enabled"] is True  # seeded at 100% rollout
    status, flag = _request(server, "GET", "/v1/insights/flags/spending_insights_v2?member_id=member_7")
    assert status == 200
    assert isinstance(flag["enabled"], bool)
    status, _ = _request(server, "GET", "/v1/insights/flags/spending_insights_v2")
    assert status == 400
