"""Tests for funnel, cohort, segmentation, IVR and root-cause modules."""

from member_ops import funnel, ivr, rootcause
from member_ops.data import generate
from tests.test_data import _contact


def test_funnel_stages_monotone():
    cs = [
        _contact(contained=True, agent_handled=False, handle_time_sec=0.0),
        _contact(), _contact(), _contact(surveyed=False, nps=None,
                                          csat=None, effort=None),
    ]
    rows = funnel.funnel(cs)
    stages = {name: (n, share) for name, n, share in rows}
    assert stages["contacts"][0] == 4
    assert stages["contained_in_self_serve"][0] == 1
    assert stages["handled_by_agent"][0] == 3
    assert stages["resolved"][0] == 4
    assert stages["surveyed"][0] == 3
    assert funnel.funnel([]) == []


def test_repeat_contact_rate():
    cs = [_contact(member_id="M1"), _contact(member_id="M1"),
          _contact(member_id="M2")]
    assert funnel.repeat_contact_rate(cs) == 0.5
    assert funnel.repeat_contact_rate([]) is None


def test_segment_table_totals():
    _, contacts = generate(seed=7)
    table = funnel.segment_table(contacts, by="product")
    assert sum(row["n"] for row in table.values()) == len(contacts)
    for row in table.values():
        assert 0 <= row["resolution_rate"] <= 1
        assert 0 <= row["fcr_rate"] <= 1


def test_cohort_repeat_rate_range():
    _, contacts = generate(seed=7)
    cohorts = funnel.cohort_repeat_rate(contacts)
    assert cohorts
    for rate in cohorts.values():
        assert 0.0 <= rate <= 1.0


def test_ivr_rates_consistent():
    _, contacts = generate(seed=7)
    assert 0 < ivr.containment_rate(contacts) < 1
    assert abs(ivr.fallback_rate(contacts)
               - (1 - ivr.containment_rate(contacts))) < 1e-9
    assert 0 < ivr.deflection_rate(contacts) < 0.5
    by_intent = ivr.task_completion_by_intent(contacts)
    assert set(by_intent) <= {"payments", "login_access", "dispute",
                              "loan_status", "card_services", "account_update"}
    for row in by_intent.values():
        assert 0 <= row["containment_rate"] <= 1


def test_ivr_lending_containment_rises_after_redesign():
    _, contacts = generate(seed=7)
    pre = [c for c in contacts if c["product"] == "lending"
           and c["week"] <= 6 and c["channel"] in ("ivr", "chatbot")]
    post = [c for c in contacts if c["product"] == "lending"
            and c["week"] >= 7 and c["channel"] in ("ivr", "chatbot")]
    pre_rate = sum(c["contained"] for c in pre) / len(pre)
    post_rate = sum(c["contained"] for c in post) / len(post)
    assert post_rate > pre_rate + 0.04  # planted +0.10 lift


def test_rootcause_pareto_sums_to_one():
    _, contacts = generate(seed=7)
    pareto = rootcause.friction_pareto(contacts)
    assert pareto
    assert abs(pareto[-1][3] - 1.0) < 1e-9
    shares = [row[2] for row in pareto]
    assert shares == sorted(shares, reverse=True)


def test_driver_table_friction_sums_to_unresolved_rate():
    _, contacts = generate(seed=7)
    table = rootcause.driver_table(contacts)
    overall_unresolved = (sum(1 for c in contacts if not c["resolved"])
                          / len(contacts))
    total_friction = sum(row["friction_score"] for row in table.values())
    assert abs(total_friction - overall_unresolved) < 1e-9
    for row in table.values():
        assert 0 <= row["unresolved_rate"] <= 1
        assert 0 <= row["repeat_member_rate"] <= 1
