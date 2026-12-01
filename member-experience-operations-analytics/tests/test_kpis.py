"""Tests for KPI definitions, checked against hand-computed values."""

from member_ops import kpis
from tests.test_data import _contact


def test_nps_score():
    # 5 promoters (9-10), 3 detractors (0-6), 2 passives -> NPS = 20.
    cs = [_contact(nps=v) for v in (10, 9, 9, 8, 7, 6, 5, 10, 9, 0)]
    assert kpis.nps_score(cs) == 20.0
    assert kpis.nps_score([]) is None
    assert kpis.nps_score([_contact(surveyed=False, nps=None)]) is None


def test_csat_and_effort():
    cs = [_contact(csat=5, effort=1), _contact(csat=4, effort=2),
          _contact(csat=3, effort=4)]
    assert kpis.csat_mean(cs) == 4.0
    assert abs(kpis.csat_top2_rate(cs) - 2 / 3) < 1e-9
    assert abs(kpis.effort_mean(cs) - 7 / 3) < 1e-9


def test_resolution_and_fcr():
    cs = [
        _contact(contained=True, agent_handled=False, resolved=True,
                 first_contact_resolution=True, handle_time_sec=0.0),
        _contact(resolved=True, first_contact_resolution=True),
        _contact(resolved=False, first_contact_resolution=False),
        _contact(resolved=False, first_contact_resolution=False,
                 escalated=True),
    ]
    assert kpis.resolution_rate(cs) == 0.5
    assert abs(kpis.fcr_rate(cs) - 1 / 3) < 1e-9
    assert kpis.aht_mean(cs) == 400.0
    assert kpis.escalation_rate(cs) == 1 / 3
    assert kpis.manual_review_rate(cs) == 0.0


def test_contact_rate_and_turnaround():
    cs = [_contact(turnaround_hours=10.0), _contact(turnaround_hours=30.0)]
    assert kpis.contact_rate_per_1000(cs, 100) == 20.0
    assert kpis.turnaround_median(cs) == 20.0
    assert kpis.turnaround_mean(cs) == 20.0
    assert kpis.contact_rate_per_1000(cs, 0) is None


def test_dashboard_keys():
    _, contacts = __import__("member_ops.data", fromlist=["generate"]).generate(seed=7)
    dash = kpis.kpi_dashboard(contacts, 2500)
    assert dash["n_contacts"] == 9000
    assert -100 <= dash["nps"] <= 100
    assert 0 <= dash["resolution_rate"] <= 1
    assert 0 <= dash["fcr_rate"] <= 1
    assert dash["aht_sec"] > 0
