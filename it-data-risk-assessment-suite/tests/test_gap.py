from risk_assessment.controls import get_control
from risk_assessment.gap import ControlTest, assess_control, gap_assessment


def test_clean_control_produces_no_gap():
    assert assess_control(ControlTest("CY-03", True, 30, 30)) == []


def test_design_gap_short_circuits_testing():
    gaps = assess_control(ControlTest("EA-01", False, 0, 0))
    assert len(gaps) == 1
    assert gaps[0].gap_type == "Design"
    assert gaps[0].severity == "High"


def test_low_pass_rate_is_critical():
    gaps = assess_control(ControlTest("CY-01", True, 12, 9))
    assert len(gaps) == 1
    assert gaps[0].severity == "Critical"
    assert "9 of 12" in gaps[0].detail


def test_mid_pass_rate_is_moderate():
    gaps = assess_control(ControlTest("AC-02", True, 20, 17))
    assert len(gaps) == 1
    assert gaps[0].severity == "Moderate"


def test_high_pass_rate_is_clean():
    assert assess_control(ControlTest("CY-02", True, 40, 38)) == []


def test_no_samples_is_unproven():
    gaps = assess_control(ControlTest("BC-01", True, 0, 0))
    assert len(gaps) == 1
    assert "unproven" in gaps[0].detail


def test_full_gap_assessment_sorts_by_severity():
    tests = [
        ControlTest("AC-02", True, 20, 17),
        ControlTest("CY-01", True, 12, 9),
        ControlTest("CY-03", True, 30, 30),
        ControlTest("EA-01", False, 0, 0),
    ]
    gaps, clean = gap_assessment(tests, get_control)
    assert [g.control_id for g in gaps] == ["CY-01", "EA-01", "AC-02"]
    assert [c.control_id for c in clean] == ["CY-03"]
    assert gaps[0].domain == "cyber security"
