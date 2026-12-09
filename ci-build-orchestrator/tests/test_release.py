"""Tests for the release train (ci_orchestrator/release.py)."""

import pytest

from ci_orchestrator.release import (
    ARTIFACT_KINDS,
    ROLLOUT_STAGES,
    Release,
    ReleaseTrain,
    release_velocity,
)


def _train(version="2.14.0", previous="2.13.0", flaky_budget=0):
    return ReleaseTrain(Release("terminal-android-sdk", "sdk",
                                version, previous),
                        flaky_budget=flaky_budget)


def test_release_rejects_unknown_kind():
    with pytest.raises(ValueError, match="unknown artifact kind"):
        Release("x", "desktop-app", "1.0.0")


def test_release_rejects_empty_version():
    with pytest.raises(ValueError, match="version must not be empty"):
        Release("x", "sdk", "")


def test_artifact_kinds_cover_terminal_surfaces():
    assert set(ARTIFACT_KINDS) == {"sdk", "android-app", "firmware"}


def test_train_advances_through_stages_in_order():
    train = _train()
    stages = []
    for _ in ROLLOUT_STAGES:
        result = train.advance(build_green=True, flaky_count=0,
                               open_incidents=0)
        stages.append(result["stage"])
    assert stages == [1, 10, 50, 100]
    assert train.fully_rolled_out


def test_train_complete_when_fully_rolled_out():
    train = _train()
    for _ in ROLLOUT_STAGES:
        result = train.advance(build_green=True, flaky_count=0,
                               open_incidents=0)
    assert result["status"] == "complete"
    again = train.advance(build_green=True, flaky_count=0,
                          open_incidents=0)
    assert again["status"] == "complete"
    assert again["stage"] == 100


def test_red_build_halts_train_with_named_reason():
    train = _train()
    result = train.advance(build_green=False, flaky_count=0,
                           open_incidents=0)
    assert result["status"] == "halted"
    assert result["stage"] == 0
    assert "build is not green" in result["reasons"]
    assert train.halted


def test_flaky_tests_over_budget_halt_train():
    train = _train(flaky_budget=1)
    result = train.advance(build_green=True, flaky_count=3,
                           open_incidents=0)
    assert result["status"] == "halted"
    assert any("flaky" in r for r in result["reasons"])


def test_open_incident_halts_train():
    train = _train()
    result = train.advance(build_green=True, flaky_count=0,
                           open_incidents=2)
    assert result["status"] == "halted"
    assert any("incident" in r for r in result["reasons"])


def test_halted_train_refuses_to_advance():
    train = _train()
    train.advance(build_green=False, flaky_count=0, open_incidents=0)
    result = train.advance(build_green=True, flaky_count=0,
                           open_incidents=0)
    assert result["status"] == "halted"
    assert result["stage"] == 0


def test_rollback_returns_previous_version_and_stops_train():
    train = _train()
    train.advance(build_green=True, flaky_count=0, open_incidents=0)
    assert train.stage == 1
    assert train.rollback() == "2.13.0"
    assert train.stage == 0
    result = train.advance(build_green=True, flaky_count=0,
                           open_incidents=0)
    assert result["status"] == "rolled-back"


def test_rollback_with_no_previous_version_returns_none():
    train = ReleaseTrain(Release("reader-firmware", "firmware", "1.0.0"))
    assert train.rollback() is None


def test_gate_checks_are_recorded():
    train = _train()
    train.advance(build_green=True, flaky_count=0, open_incidents=0)
    train.advance(build_green=False, flaky_count=0, open_incidents=0)
    assert len(train.gates) == 2
    assert train.gates[0]["passed"] is True
    assert train.gates[1]["passed"] is False


def test_release_velocity_from_history():
    history = [
        {"version": "2.12.0", "ready_day": 0, "full_rollout_day": 3},
        {"version": "2.13.0", "ready_day": 7, "full_rollout_day": 9},
        {"version": "2.14.0", "ready_day": 14, "full_rollout_day": 18},
    ]
    metrics = release_velocity(history)
    assert metrics["releases"] == 3
    assert metrics["releases_per_week"] == 1.5
    assert metrics["mean_days_between_releases"] == 7.0
    assert metrics["mean_days_ready_to_full_rollout"] == 3.0


def test_release_velocity_single_release_has_no_gap():
    metrics = release_velocity(
        [{"version": "1.0.0", "ready_day": 0, "full_rollout_day": 2}])
    assert metrics["releases"] == 1
    assert metrics["mean_days_between_releases"] is None
    assert metrics["mean_days_ready_to_full_rollout"] == 2.0


def test_release_velocity_empty_history():
    metrics = release_velocity([])
    assert metrics == {"releases": 0, "releases_per_week": 0.0,
                       "mean_days_between_releases": None,
                       "mean_days_ready_to_full_rollout": None}
