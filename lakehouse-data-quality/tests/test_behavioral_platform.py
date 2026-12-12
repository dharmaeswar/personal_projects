import pytest

from lakehouse.behavioral_platform import (
    choose_pattern, estimate_partition, lineage, plan_partitions,
    recommend_partition_rows, schema_compatibility, topo_order,
    validate_events)

GOOD = {"event_id": "e1", "user_id": "u1", "event_type": "purchase",
        "event_time": "2026-12-11T10:00:00Z", "consent": True, "amount": 42.5}


def test_accepts_valid_consented_event():
    r = validate_events([GOOD])
    assert r.accepted == [GOOD] and r.quarantined == []


def test_no_consent_quarantined_for_privacy():
    r = validate_events([{**GOOD, "consent": False}])
    assert r.accepted == [] and r.quarantined[0][1] == "privacy:no-consent"


def test_missing_and_unknown_and_duplicate():
    r = validate_events([GOOD, dict(GOOD),
                         {**GOOD, "event_id": "e2", "event_type": "click"},
                         {**GOOD, "event_id": "e3", "user_id": ""}])
    reasons = [reason for _, reason in r.quarantined]
    assert reasons == ["duplicate:event_id", "unknown:event_type",
                       "missing:user_id"]


def test_purchase_amount_validated():
    r = validate_events([{**GOOD, "amount": -1}])
    assert r.quarantined[0][1] == "invalid:amount"


def test_adding_nullable_column_is_fully_compatible():
    old = {"id": ("string", False)}
    new = {"id": ("string", False), "campaign": ("string", True)}
    v = schema_compatibility(old, new)
    assert v["full"] and v["added"] == ["campaign"]


def test_removing_required_column_breaks_both():
    old = {"id": ("string", False), "amount": ("double", False)}
    v = schema_compatibility(old, {"id": ("string", False)})
    assert not v["backward"] and not v["forward"]


def test_retype_and_tightening_detected():
    old = {"amount": ("double", True)}
    v = schema_compatibility(old, {"amount": ("string", False)})
    assert v["retyped"] == ["amount"] and v["tightened"] == ["amount"]
    assert not v["full"]


def test_partition_plan_one_job_per_partition_idempotent():
    jobs = plan_partitions(["2026-12-11", "2026-12-10"], ["purchases", "visits"])
    assert len(jobs) == 4
    assert jobs == plan_partitions(["2026-12-10", "2026-12-11"],
                                   ["visits", "purchases"])
    assert jobs[0]["output"].endswith("dt=2026-12-10")


def test_pattern_selection():
    assert choose_pattern(1, False, False) == "streaming"
    assert choose_pattern(60, True, True) == "push-batch-dedup"
    assert choose_pattern(60, True, False) == "push-batch"
    assert choose_pattern(60, False, False) == "pull-batch"


def test_topo_order_and_cycle_and_unknown():
    graph = {"gold": ["silver"], "silver": ["bronze"], "bronze": []}
    assert topo_order(graph) == ["bronze", "silver", "gold"]
    with pytest.raises(ValueError):
        topo_order({"a": ["b"], "b": ["a"]})
    with pytest.raises(ValueError):
        topo_order({"a": ["missing"]})


def test_lineage_ancestors():
    graph = {"mart": ["silver_a", "silver_b"], "silver_a": ["bronze"],
             "silver_b": ["bronze"], "bronze": []}
    assert lineage(graph, "mart") == ["bronze", "silver_a", "silver_b"]


def test_estimate_and_recommendation():
    est = estimate_partition(1_000_000, 500)
    assert est["gb"] == 0.5 and est["seconds"] == 5.0
    assert recommend_partition_rows(600) == 120_000_000
    with pytest.raises(ValueError):
        estimate_partition(-1, 500)
