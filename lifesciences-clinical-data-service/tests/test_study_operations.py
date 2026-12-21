from clinical_service.study_operations import (
    InterfaceField, decision_support, phase_summary, seed_milestones,
    seed_spec, validate_interface_spec,
)


def test_seed_spec_clean():
    assert validate_interface_spec(seed_spec()) == []


def test_spec_problems_found():
    bad = [InterfaceField("demographics", "age years", "", "text", True),
           InterfaceField("DM", "AGE", "Age", "num", False),
           InterfaceField("DM", "AGE", "Age again", "num", False)]
    problems = validate_interface_spec(bad)
    assert len(problems) >= 4


def test_phase_summary_counts():
    s = phase_summary(seed_milestones())
    assert s["startup"] == {"total": 3, "done": 3, "late": 1,
                            "on_time_rate": 2 / 3}
    assert s["conduct"]["done"] == 1 and s["closeout"]["done"] == 0
    assert s["closeout"]["on_time_rate"] is None


def test_decision_support_flags_open_and_late_phase():
    flags = decision_support(seed_milestones())
    assert any("database lock" in f for f in flags)
    assert any("startup" in f and "below 80%" in f for f in flags)


def test_empty_inputs():
    assert validate_interface_spec([]) == []
    assert decision_support([]) == []
    assert phase_summary([])["startup"]["total"] == 0
