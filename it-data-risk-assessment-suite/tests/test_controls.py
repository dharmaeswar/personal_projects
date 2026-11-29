import pytest

from risk_assessment.controls import (CONTROL_BASELINE, controls_for_domain,
                                      controls_for_framework, get_control)


def test_baseline_covers_all_jd_domains():
    domains = {c.domain for c in CONTROL_BASELINE}
    expected = {"application development", "cyber security",
                "enterprise architecture",
                "business continuity and disaster recovery",
                "data governance", "data quality", "change management"}
    assert expected <= domains
    assert len(CONTROL_BASELINE) == 12


def test_controls_for_domain():
    assert len(controls_for_domain("cyber security")) == 3
    assert controls_for_domain("no such domain") == []


def test_controls_for_framework():
    ffiec = controls_for_framework("FFIEC")
    assert len(ffiec) >= 9
    glba = controls_for_framework("GLBA")
    assert {c.control_id for c in glba} == {"CY-01", "DG-01"}
    nist = controls_for_framework("NIST")
    assert len(nist) == 12


def test_get_control_and_unknown_id():
    assert get_control("BC-01").name == "Recovery testing"
    with pytest.raises(KeyError):
        get_control("ZZ-99")
