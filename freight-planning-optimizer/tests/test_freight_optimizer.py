"""Tests for the freight planning optimizer: rules, scoring, workflow, API."""
import json
import threading

import pytest

from freight_optimizer.api import STORE, Handler, _plan_json
from freight_optimizer.models import CarrierOption, Shipment
from freight_optimizer.optimizer import optimize
from freight_optimizer.rules import evaluate
from freight_optimizer.workflow import EventLog, transition


def ship(sid="S-1", origin="Chicago, IL", dest="Dallas, TX", weight=20000,
         service="standard", hazmat=False):
    return Shipment(sid, origin, dest, weight, 10, service, hazmat=hazmat)


def opt(oid="O-1", carrier="Carrier A", origin="Chicago, IL", dest="Dallas, TX",
        cpm=2.0, miles=925, days=3, cap=50000, hazmat_ok=False,
        levels=("standard", "expedited")):
    return CarrierOption(oid, carrier, origin, dest, cpm, miles, days, cap,
                         service_levels=levels, hazmat_ok=hazmat_ok)


# --- rules engine ---

def test_eligible_option_passes_all_rules():
    assert evaluate(opt(), ship(), 50000) == []


def test_lane_mismatch_rejected():
    assert "lane-mismatch" in evaluate(opt(), ship(dest="Denver, CO"), 50000)


def test_hazmat_requires_hazmat_option():
    assert "hazmat-not-allowed" in evaluate(opt(), ship(hazmat=True), 50000)
    assert evaluate(opt(hazmat_ok=True), ship(hazmat=True), 50000) == []


def test_expedited_needs_fast_transit():
    assert "transit-too-slow-for-expedited" in evaluate(opt(days=3), ship(service="expedited"), 50000)
    assert evaluate(opt(days=2), ship(service="expedited"), 50000) == []


def test_insufficient_capacity_rejected():
    assert "insufficient-capacity" in evaluate(opt(cap=10000), ship(weight=20000), 10000)


# --- optimizer ---

def test_cheapest_fast_option_wins_and_cost_totals():
    plan = optimize("P-1", [ship(weight=10000)],
                    [opt("O-1", cpm=2.0, days=3), opt("O-2", "Carrier B", cpm=3.0, days=2)])
    assert len(plan.assignments) == 1
    assert plan.assignments[0].option_id == "O-1"
    assert plan.total_cost == pytest.approx(2.0 * 925)


def test_heaviest_shipment_claims_capacity_first():
    plan = optimize("P-2", [ship("S-1", weight=10000), ship("S-2", weight=45000)],
                    [opt(cap=50000)])
    assert plan.assignments[0].shipment_id == "S-2"
    assert plan.unassigned == ["S-1"]  # only 5000 lb capacity left


def test_unassignable_shipment_listed_not_forced():
    plan = optimize("P-3", [ship(weight=60000)], [opt(cap=50000)])
    assert plan.assignments == []
    assert plan.unassigned == ["S-1"]
    assert plan.total_cost == 0.0


def test_service_score_counts_expedited_on_fast_options():
    plan = optimize("P-4", [ship("S-1", service="expedited", weight=10000)],
                    [opt(days=2)])
    assert plan.service_score == 1.0


def test_utilization_is_weight_over_capacity():
    plan = optimize("P-5", [ship(weight=25000)], [opt(cap=50000)])
    assert plan.assignments[0].utilization == pytest.approx(0.5)


# --- workflow ---

def test_workflow_happy_path_and_events():
    log = EventLog()
    seen = []
    log.subscribe(seen.append)
    plan = optimize("P-6", [ship()], [opt()])
    transition(plan, "VALIDATED", log)
    transition(plan, "APPROVED", log)
    assert plan.status == "APPROVED"
    assert [e.event_type for e in seen] == ["plan_transition", "plan_transition"]


def test_approve_blocked_with_unassigned_shipments():
    log = EventLog()
    plan = optimize("P-7", [ship(weight=60000)], [opt(cap=50000)])
    transition(plan, "VALIDATED", log) if plan.assignments else None
    plan2 = optimize("P-8", [ship("S-1", weight=10000), ship("S-2", weight=60000)],
                     [opt(cap=50000)])
    transition(plan2, "VALIDATED", log)
    with pytest.raises(ValueError, match="unassigned"):
        transition(plan2, "APPROVED", log)


def test_illegal_transition_rejected():
    log = EventLog()
    plan = optimize("P-9", [ship()], [opt()])
    with pytest.raises(ValueError, match="cannot move"):
        transition(plan, "EXECUTED", log)


def test_empty_plan_cannot_validate():
    log = EventLog()
    plan = optimize("P-10", [ship(weight=60000)], [opt(cap=50000)])
    with pytest.raises(ValueError, match="no assignments"):
        transition(plan, "VALIDATED", log)


# --- API ---

def _payload():
    return {
        "plan_id": "API-1",
        "shipments": [{"shipment_id": "S-1", "origin": "Chicago, IL",
                       "destination": "Dallas, TX", "weight_lb": 10000,
                       "pallets": 5, "service_level": "standard"}],
        "options": [{"option_id": "O-1", "carrier": "Carrier A",
                     "origin": "Chicago, IL", "destination": "Dallas, TX",
                     "cost_per_mile": 2.0, "miles": 925, "transit_days": 3,
                     "capacity_lb": 50000}],
    }


def test_api_create_and_approve_flow():
    store = STORE
    store.plans.clear()
    plan = store.create_plan(_payload())
    assert plan.summary()["assigned"] == 1
    store.move("API-1", "VALIDATED")
    store.move("API-1", "APPROVED")
    assert store.plans["API-1"].status == "APPROVED"
    events = store.log.for_plan("API-1")
    assert any(e.event_type == "plan_created" for e in events)
    assert store.counters["plans_approved"] >= 1


def test_api_plan_json_round_trips():
    plan = optimize("P-11", [ship()], [opt()])
    data = _plan_json(plan)
    assert data["plan_id"] == "P-11"
    assert data["assignments"][0]["carrier"] == "Carrier A"
