"""Tests for the member digital-experience experiment (Oscar addition)."""
import pytest

from customer_success import member_experience


@pytest.fixture(scope="module")
def members():
    return member_experience.generate_members()


def test_generate_members_is_deterministic():
    assert member_experience.generate_members() == member_experience.generate_members()
    assert len(member_experience.generate_members()) == 2000


def test_generate_members_fields_and_ranges(members):
    m = members[0]
    assert set(m) >= {"member_id", "treat", "pre_sessions",
                      "time_to_first_action_days", "sessions_30d",
                      "experience_score"}
    assert 1 <= m["time_to_first_action_days"] <= 40
    assert 0 <= m["sessions_30d"] <= 60
    assert 0 <= m["experience_score"] <= 100


def test_member_experiment_finds_planted_effects(members):
    res = member_experience.evaluate_member_experiment(members)
    # SRM: the split is randomized, so no mismatch.
    assert res["srm"]["p"] > 0.05, res["srm"]
    # Primary metric: planted -4 days to first key action.
    assert res["time_to_first_action"]["p"] < 0.001
    assert -6 < res["time_to_first_action"]["diff"] < -2
    # Secondary: planted +1.5 sessions in 30 days.
    assert res["sessions_30d"]["p"] < 0.001
    assert 0.5 < res["sessions_30d"]["diff"] < 2.5
    # CUPED: pre-period sessions strongly predict post-period sessions,
    # and the adjusted estimate keeps the planted lift.
    assert res["cuped_theta"] > 0.3, res["cuped_theta"]
    assert 0.5 < res["sessions_30d_cuped"]["diff"] < 2.5
    # Experience score: planted +4 points.
    assert res["experience_score"]["p"] < 0.001
    assert 2 < res["experience_score"]["diff"] < 6
    assert res["recommendation"] == "SHIP"
