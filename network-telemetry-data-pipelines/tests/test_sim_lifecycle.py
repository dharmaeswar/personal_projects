import pytest

from telemetry.sim_lifecycle import (
    SimRegistry,
    agentic_triage,
    migrate_wave,
    validate_migration_plan,
)

PLAN = {
    "target_cloud": "aws",
    "wave_size": 2,
    "pre_cutover_checks": [
        "data_reconciliation",
        "lifecycle_smoke_test",
        "rollback_plan",
    ],
    "downtime_minutes": 0,
}


def _registry():
    reg = SimRegistry()
    reg.register("89014103211118510720", "310260123456789", "esim")
    reg.register("89014103211118510721", "310260123456790", "sim")
    reg.register("89014103211118510722", "310260123456791", "esim")
    return reg


def test_register_and_summary():
    reg = _registry()
    s = reg.summary()
    assert s["total"] == 3
    assert s["by_kind"] == {"esim": 2, "sim": 1}
    assert s["by_state"] == {"manufactured": 3}
    assert s["by_cloud"] == {"on-prem": 3}


@pytest.mark.parametrize(
    "iccid,imsi,kind",
    [
        ("123", "310260123456789", "esim"),               # bad ICCID
        ("89014103211118510720", "123", "esim"),          # bad IMSI
        ("89014103211118510720", "310260123456789", "x"), # bad kind
    ],
)
def test_register_rejects_bad_identifiers(iccid, imsi, kind):
    with pytest.raises(ValueError):
        SimRegistry().register(iccid, imsi, kind)


def test_duplicate_iccid_and_imsi_rejected():
    reg = _registry()
    with pytest.raises(ValueError):
        reg.register("89014103211118510720", "310260999999999", "sim")
    with pytest.raises(ValueError):
        reg.register("89014103211118510799", "310260123456789", "sim")


def test_lifecycle_happy_path_and_history():
    p = _registry().get("89014103211118510720")
    assert p.transition("provisioned") == "provisioned"
    assert p.transition("active") == "active"
    assert p.transition("suspended") == "suspended"
    assert p.transition("active") == "active"
    assert p.history == [
        "manufactured->provisioned",
        "provisioned->active",
        "active->suspended",
        "suspended->active",
    ]


def test_illegal_transition_rejected():
    p = _registry().get("89014103211118510720")
    with pytest.raises(ValueError):
        p.transition("active")  # manufactured cannot jump to active
    p.transition("retired")
    with pytest.raises(ValueError):
        p.transition("provisioned")  # retired is terminal


def test_validate_migration_plan():
    assert validate_migration_plan(PLAN) == []
    errors = validate_migration_plan({"target_cloud": "oracle", "wave_size": 0})
    assert any("target_cloud" in e for e in errors)
    assert any("wave_size" in e for e in errors)
    assert sum("missing pre-cutover check" in e for e in errors) == 3


def test_migrate_wave_moves_profiles_and_reports_rejects():
    reg = _registry()
    reg.get("89014103211118510721").transition("retired")
    result = migrate_wave(
        reg, ["89014103211118510720", "89014103211118510721"], PLAN
    )
    assert result["migrated"] == ["89014103211118510720"]
    assert result["rejected"] == [
        {"iccid": "89014103211118510721", "reason": "retired profile"}
    ]
    assert result["success_rate"] == 0.5
    assert reg.get("89014103211118510720").cloud == "aws"
    assert reg.summary()["by_cloud"] == {"aws": 1, "on-prem": 2}


def test_migrate_wave_unknown_and_already_migrated():
    reg = _registry()
    migrate_wave(reg, ["89014103211118510720"], PLAN)
    result = migrate_wave(
        reg, ["89014103211118510720", "89014103211118519999"], PLAN
    )
    reasons = {r["reason"] for r in result["rejected"]}
    assert reasons == {"already on target cloud", "unknown ICCID"}
    assert result["migrated"] == []


def test_migrate_wave_rejects_oversized_wave_and_bad_plan():
    reg = _registry()
    with pytest.raises(ValueError):
        migrate_wave(
            reg,
            ["89014103211118510720", "89014103211118510721",
             "89014103211118510722"],
            PLAN,
        )
    with pytest.raises(ValueError):
        migrate_wave(reg, ["89014103211118510720"], {"target_cloud": "aws"})


def test_agentic_triage_orders_by_severity_with_evidence():
    actions = agentic_triage({
        "provisioning_error_rate": 0.08,
        "profiles_stuck_suspended": 250,
        "activation_latency_p95_s": 90,
        "migration_reconciliation_mismatches": 3,
    })
    assert [a["action"] for a in actions] == [
        "pause_provisioning_wave",
        "halt_migration_and_reconcile",
        "audit_suspended_profiles",
        "scale_activation_workers",
    ]
    assert all(a["evidence"] for a in actions)


def test_agentic_triage_healthy_platform_proposes_nothing():
    assert agentic_triage({
        "provisioning_error_rate": 0.01,
        "profiles_stuck_suspended": 5,
        "activation_latency_p95_s": 12,
        "migration_reconciliation_mismatches": 0,
    }) == []
