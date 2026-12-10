import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from telemetry.transport_automation import (  # noqa: E402
    STEP_NAMES, TransportDesign, TransportOrchestrator, check_capacity,
    plan_workflow, required_capacity_gbps, validate_design)

INVENTORY = {("SEA", "PDX"): 200.0, ("SEA", "SFO"): 50.0}


def design(**over):
    base = dict(design_id="TD-1", site_a="SEA", site_b="PDX",
                bandwidth_gbps=40.0, vlan=120, latency_budget_ms=10.0,
                redundancy="1+1")
    base.update(over)
    return TransportDesign(**base)


def test_valid_design_has_no_errors():
    assert validate_design(design()) == []


def test_validation_catches_bad_vlan_and_bandwidth():
    errors = validate_design(design(vlan=5000, bandwidth_gbps=0))
    assert any("vlan" in e for e in errors)
    assert any("bandwidth" in e for e in errors)


def test_validation_catches_same_site_and_bad_redundancy():
    errors = validate_design(design(site_b="SEA", redundancy="triple"))
    assert any("must differ" in e for e in errors)
    assert any("redundancy" in e for e in errors)


def test_redundant_design_reserves_double_capacity():
    assert required_capacity_gbps(design()) == 80.0
    assert required_capacity_gbps(design(redundancy="none")) == 40.0


def test_capacity_check_passes_and_fails():
    assert check_capacity(design(), INVENTORY) == []
    errors = check_capacity(
        design(site_b="SFO", bandwidth_gbps=40.0), INVENTORY)
    assert any("insufficient capacity" in e for e in errors)


def test_capacity_check_unknown_link():
    errors = check_capacity(design(site_b="DEN"), INVENTORY)
    assert any("no transport link" in e for e in errors)


def test_plan_is_ordered_with_unique_idempotency_keys():
    steps = plan_workflow(design())
    assert [s.name for s in steps] == list(STEP_NAMES)
    assert len({s.idempotency_key for s in steps}) == len(steps)
    assert all(s.rollback_action == f"undo_{s.name}" for s in steps)


def test_plan_keys_are_deterministic():
    assert plan_workflow(design()) == plan_workflow(design())


def test_successful_run_completes_all_steps():
    orch = TransportOrchestrator(INVENTORY)
    result = orch.run(design())
    assert result.status == "completed"
    assert result.completed_steps == list(STEP_NAMES)
    assert result.rolled_back_steps == []


def test_transient_failures_retry_then_succeed():
    orch = TransportOrchestrator(INVENTORY)
    result = orch.run(design(), fail_plan={"provision_links": 2})
    assert result.status == "completed"
    assert result.attempts["provision_links"] == 3
    assert orch.metrics["retries"] == 2


def test_permanent_failure_rolls_back_in_reverse():
    orch = TransportOrchestrator(INVENTORY)
    result = orch.run(design(), fail_plan={"configure_qos": -1})
    assert result.status == "rolled_back"
    assert result.rolled_back_steps == [
        "provision_links", "reserve_capacity", "validate_design"]


def test_retries_exhausted_rolls_back():
    orch = TransportOrchestrator(INVENTORY, max_retries=2)
    result = orch.run(design(), fail_plan={"verify_telemetry": 9})
    assert result.status == "rolled_back"
    assert result.attempts["verify_telemetry"] == 3


def test_invalid_design_is_rejected_without_steps():
    orch = TransportOrchestrator(INVENTORY)
    result = orch.run(design(vlan=0))
    assert result.status == "rejected"
    assert result.completed_steps == []
    assert orch.metrics["rejected"] == 1


def test_dry_run_plans_without_executing():
    orch = TransportOrchestrator(INVENTORY)
    result = orch.run(design(), dry_run=True)
    assert result.status == "dry_run"
    assert len(result.audit_log) == len(STEP_NAMES)
    assert orch.metrics["runs"] == 0


def test_completed_design_replay_is_idempotent():
    orch = TransportOrchestrator(INVENTORY)
    first = orch.run(design())
    second = orch.run(design(), fail_plan={"provision_links": -1})
    assert second is first
    assert orch.metrics["replays"] == 1


def test_observability_summary():
    orch = TransportOrchestrator(INVENTORY)
    orch.run(design())
    orch.run(design(design_id="TD-2"), fail_plan={"activate_service": -1})
    summary = orch.observability_summary()
    assert summary["runs"] == 2
    assert summary["completed"] == 1
    assert summary["rolled_back"] == 1
    assert summary["success_rate"] == 0.5
