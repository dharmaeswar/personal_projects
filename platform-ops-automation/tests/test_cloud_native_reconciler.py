import pytest

from ops.cloud_native_reconciler import (
    backoff_seconds, check_ha_placement, reconcile, triage,
)

DESIRED = {"replicas": 6, "image": "app:1.4.0", "config_version": "v9"}


def test_converged_no_actions():
    obs = dict(DESIRED, ready_replicas=6, failures=0)
    r = reconcile(DESIRED, obs)
    assert r["converged"] is True and r["actions"] == []
    assert r["retry_after_seconds"] == 0


def test_scale_up_and_roll_ordered():
    obs = {"replicas": 4, "image": "app:1.3.0", "config_version": "v9",
           "ready_replicas": 4, "failures": 0}
    r = reconcile(DESIRED, obs)
    assert [a["action"] for a in r["actions"]] == ["scale_up", "roll_image"]
    assert r["converged"] is False


def test_scale_down_and_config():
    obs = {"replicas": 9, "image": "app:1.4.0", "config_version": "v8",
           "ready_replicas": 9}
    r = reconcile(DESIRED, obs)
    assert [a["action"] for a in r["actions"]] == ["scale_down", "update_config"]


def test_scale_from_zero_skips_roll():
    obs = {"replicas": 0, "image": "app:1.3.0", "config_version": "v9",
           "ready_replicas": 0}
    r = reconcile(DESIRED, obs)
    assert [a["action"] for a in r["actions"]] == ["scale_up"]


def test_not_ready_not_converged():
    obs = dict(DESIRED, ready_replicas=3)
    assert reconcile(DESIRED, obs)["converged"] is False


def test_backoff_growth_and_cap():
    assert backoff_seconds(0) == 0
    assert backoff_seconds(1) == 5
    assert backoff_seconds(3) == 20
    assert backoff_seconds(20) == 300
    with pytest.raises(ValueError):
        backoff_seconds(-1)


def test_retry_after_uses_failures():
    obs = {"replicas": 4, "image": "app:1.4.0", "config_version": "v9",
           "ready_replicas": 4, "failures": 2}
    assert reconcile(DESIRED, obs)["retry_after_seconds"] == 10


def test_invalid_replicas_rejected():
    with pytest.raises(ValueError):
        reconcile({"replicas": -1}, DESIRED)
    with pytest.raises(ValueError):
        reconcile(DESIRED, {"replicas": True})


def test_ha_balanced_ok():
    r = check_ha_placement({"a": 2, "b": 2, "c": 2})
    assert r["ok"] is True and r["total"] == 6


def test_ha_single_zone_fails():
    r = check_ha_placement({"a": 3})
    assert r["ok"] is False
    assert any("fewer than 2 zones" in p for p in r["problems"])


def test_ha_zone_share_cap():
    r = check_ha_placement({"a": 5, "b": 1})
    assert r["ok"] is False
    assert any("60% cap" in p for p in r["problems"])


def test_ha_zero_replicas_and_invalid():
    assert check_ha_placement({"a": 0, "b": 0})["ok"] is False
    with pytest.raises(ValueError):
        check_ha_placement({})
    with pytest.raises(ValueError):
        check_ha_placement({"a": -1})


def test_triage_known_and_unknown():
    assert triage("CrashLoopBackOff")
    assert triage(" pvc_pending ")
    assert triage("unknown_symptom") == []
    with pytest.raises(ValueError):
        triage(None)
