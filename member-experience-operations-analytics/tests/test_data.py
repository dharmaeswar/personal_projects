"""Tests for the synthetic data generator."""

from member_ops.data import (generate, generate_members, generate_contacts,
                             SELF_SERVE, TREATMENT_START_WEEK)


def _contact(**over):
    base = {
        "contact_id": "C00001", "member_id": "M00001", "week": 3,
        "channel": "phone", "product": "checking", "intent": "payments",
        "contained": False, "agent_handled": True, "treatment": False,
        "handle_time_sec": 400.0, "first_contact_resolution": True,
        "escalated": False, "manual_review": False,
        "turnaround_hours": 20.0, "resolved": True, "surveyed": True,
        "nps": 9, "csat": 5, "effort": 2,
    }
    base.update(over)
    return base


def test_generate_is_deterministic():
    _, c1 = generate(seed=7)
    _, c2 = generate(seed=7)
    assert c1 == c2
    _, c3 = generate(seed=8)
    assert c1 != c3


def test_generate_counts_and_schema():
    members, contacts = generate(n_members=100, n_contacts=500, seed=7)
    assert len(members) == 100
    assert len(contacts) == 500
    required = {"contact_id", "member_id", "week", "channel", "product",
                "intent", "contained", "agent_handled", "treatment",
                "handle_time_sec", "first_contact_resolution", "escalated",
                "manual_review", "turnaround_hours", "resolved",
                "surveyed", "nps", "csat", "effort"}
    for c in contacts:
        assert required <= set(c)
        assert 1 <= c["week"] <= 12
        assert c["contained"] == (not c["agent_handled"])


def test_containment_only_self_serve():
    _, contacts = generate(seed=7)
    for c in contacts:
        if c["contained"]:
            assert c["channel"] in SELF_SERVE
            assert c["handle_time_sec"] == 0.0
        if c["channel"] not in SELF_SERVE:
            assert not c["contained"]


def test_treatment_only_from_week_7():
    _, contacts = generate(seed=7)
    for c in contacts:
        if c["treatment"]:
            assert c["week"] >= TREATMENT_START_WEEK
            assert c["agent_handled"]


def test_survey_fields_consistent():
    _, contacts = generate(seed=7)
    for c in contacts:
        if c["surveyed"]:
            assert c["nps"] is not None and 0 <= c["nps"] <= 10
            assert c["csat"] is not None and 1 <= c["csat"] <= 5
            assert c["effort"] is not None and 1 <= c["effort"] <= 5
        else:
            assert c["nps"] is None and c["csat"] is None
            assert c["effort"] is None
