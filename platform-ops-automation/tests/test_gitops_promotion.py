"""Tests for ops.gitops_promotion — Argo CD sync, Kargo promotion, Rollouts canary."""

from ops.gitops_promotion import (
    Application,
    Rollout,
    promote,
    rollback_plan,
    sync_status,
)


def _app(**over):
    kw = dict(name="unified-platform", namespace="up-prod",
              repo_url="https://git.example.com/drw/up.git",
              target_revision="abc1234",
              desired_image="up-service:1.4.0", desired_replicas=3,
              previous_revision="abc1200")
    kw.update(over)
    return Application(**kw)


def _live(**over):
    state = {"image": "up-service:1.4.0", "replicas": 3, "unhealthy_pods": 0}
    state.update(over)
    return state


# ------------------------------------------------------------ sync status

def test_synced_when_live_matches_desired():
    status, reasons = sync_status(_app(), _live())
    assert status == "Synced"
    assert reasons == []


def test_out_of_sync_on_image_drift():
    status, reasons = sync_status(_app(), _live(image="up-service:1.3.0"))
    assert status == "OutOfSync"
    assert any("1.3.0" in r for r in reasons)


def test_out_of_sync_on_replica_drift():
    status, reasons = sync_status(_app(), _live(replicas=2))
    assert status == "OutOfSync"
    assert any("replica" in r for r in reasons)


def test_degraded_when_pods_unhealthy_even_if_image_matches():
    status, reasons = sync_status(_app(), _live(unhealthy_pods=1))
    assert status == "Degraded"
    assert any("unhealthy" in r for r in reasons)


# ------------------------------------------------------------ promotion

STAGES = [
    {"name": "dev", "requires_approval": False},
    {"name": "staging", "requires_approval": False},
    {"name": "prod", "requires_approval": True},
]


def test_promotion_reaches_prod_when_synced_and_approved():
    result = promote(_app(), STAGES, approvals={"prod"})
    assert result["promoted"] is True
    assert result["reached"] == "prod"
    assert [s["status"] for s in result["stages"]] == ["promoted"] * 3


def test_promotion_stops_without_prod_approval():
    result = promote(_app(), STAGES, approvals=set())
    assert result["promoted"] is False
    assert result["reached"] == "prod"
    assert result["stages"][-1]["status"] == "blocked"
    assert "approval" in result["stages"][-1]["reason"]


def test_promotion_stops_at_first_out_of_sync_stage():
    live = {"dev": _live(), "staging": _live(image="up-service:1.3.0")}
    result = promote(_app(), STAGES, approvals={"prod"}, live_by_stage=live)
    assert result["promoted"] is False
    assert result["reached"] == "staging"
    assert len(result["stages"]) == 2


# ------------------------------------------------------------ canary rollout

def test_canary_advances_through_weights_and_promotes():
    rollout = Rollout(_app())
    assert rollout.advance(0.001)["weight"] == 10
    assert rollout.advance(0.002)["weight"] == 25
    assert rollout.advance(0.0)["weight"] == 50
    final = rollout.advance(0.005)
    assert final["weight"] == 100
    assert final["status"] == "Promoted"


def test_canary_rolls_back_when_error_rate_over_threshold():
    rollout = Rollout(_app())
    rollout.advance(0.001)
    result = rollout.advance(0.05)
    assert result["status"] == "RolledBack"
    assert result["revision"] == "abc1200"
    assert result["weight"] == 0


def test_finished_rollout_does_not_advance_further():
    rollout = Rollout(_app())
    for _ in range(4):
        rollout.advance(0.0)
    assert rollout.advance(0.0)["status"] == "Promoted"
    assert rollout.weight == 100


# ------------------------------------------------------------ rollback plan

def test_rollback_plan_names_previous_revision():
    plan = rollback_plan(_app())
    assert plan["to_revision"] == "abc1200"
    assert plan["from_revision"] == "abc1234"
    assert len(plan["steps"]) == 3


def test_rollback_plan_none_without_previous_revision():
    assert rollback_plan(_app(previous_revision=None)) is None
