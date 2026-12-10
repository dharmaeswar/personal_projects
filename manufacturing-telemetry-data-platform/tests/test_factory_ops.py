"""Tests for the factory application layer (SPC, MES, config, L3 support)."""

import pytest

from telemetry_platform.factory_ops import (ConfigChange, Incident, MesBoard,
                                            on_call_summary, spc_check)


def test_spc_flags_point_beyond_3sigma():
    baseline = [100.0, 101.0, 99.0, 100.5, 99.5] * 4
    result = spc_check([100.0, 130.0], baseline=baseline)
    assert [v["rule"] for v in result.violations] == ["beyond_3sigma"]
    assert result.ucl < 130.0


def test_spc_flags_run_of_8_above_mean():
    baseline = [90.0, 110.0] * 10  # mean 100, wide limits
    result = spc_check([101.0] * 8, baseline=baseline)
    assert [v["rule"] for v in result.violations] == ["run_of_8"]


def test_spc_rejects_too_few_values():
    with pytest.raises(ValueError):
        spc_check([1.0])


def test_mes_work_order_lifecycle_and_completion():
    board = MesBoard()
    order = board.create("WO-1", "wafer-lot", 10, idempotency_key="k1")
    order.transition("RELEASED", actor="planner")
    order.transition("IN_PROGRESS", actor="operator")
    order.record_completion(4)
    order.record_completion(6)
    assert order.status == "COMPLETED"
    assert board.board() == {"COMPLETED": 1}


def test_mes_create_is_idempotent_and_rejects_duplicates():
    board = MesBoard()
    first = board.create("WO-1", "wafer-lot", 10, idempotency_key="k1")
    again = board.create("WO-1", "wafer-lot", 10, idempotency_key="k1")
    assert again is first
    with pytest.raises(ValueError):
        board.create("WO-1", "wafer-lot", 5, idempotency_key="k2")


def test_mes_illegal_transition_and_over_completion_rejected():
    board = MesBoard()
    order = board.create("WO-2", "wafer-lot", 3, idempotency_key="k3")
    with pytest.raises(ValueError):
        order.transition("COMPLETED", actor="operator")
    order.transition("RELEASED", actor="planner")
    order.transition("IN_PROGRESS", actor="operator")
    with pytest.raises(ValueError):
        order.record_completion(4)


def test_config_change_needs_independent_approval_and_rolls_back():
    config = {"spc.limit_factor": "3.0"}
    change = ConfigChange(system="mes", key="spc.limit_factor",
                          new_value="2.5", reason="tighter drift detection",
                          requester="dharma", rollback_value="3.0")
    with pytest.raises(ValueError):
        change.apply(config)  # no approver yet
    change.approver = "dharma"
    with pytest.raises(ValueError):
        change.apply(config)  # approver == requester
    change.approver = "fab-lead"
    change.apply(config)
    assert config["spc.limit_factor"] == "2.5"
    assert len(change.checksum) == 16
    change.rollback(config)
    assert config["spc.limit_factor"] == "3.0"


def test_l3_incident_sla_runbook_and_summary():
    inc = Incident("INC-1", "mes_sync_outage", "SEV1", opened_minute=0)
    assert "MES queue" in inc.runbook
    assert not inc.sla_breached(now_minute=30)
    assert inc.sla_breached(now_minute=31)
    with pytest.raises(ValueError):
        inc.resolve()  # must triage first
    inc.triage(owner="oncall-a")
    summary = on_call_summary([inc], now_minute=45)
    assert summary == {"open": 1, "breached": ["INC-1"],
                       "by_severity": {"SEV1": 1, "SEV2": 0, "SEV3": 0}}
    inc.resolve()
    assert on_call_summary([inc], now_minute=999)["open"] == 0
