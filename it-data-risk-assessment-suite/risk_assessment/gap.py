"""Gap assessments: test each baseline control's design and operating
effectiveness against its regulatory / industry requirement and
record gaps with a severity and an owner-facing action.

Design is judged on whether the control exists and is documented;
effectiveness is judged on test evidence (sample pass rate). A control
with a design gap is a finding even before testing starts.
"""

from dataclasses import dataclass

SEVERITY_ORDER = {"Low": 0, "Moderate": 1, "High": 2, "Critical": 3}


@dataclass
class ControlTest:
    control_id: str
    design_documented: bool
    samples_tested: int
    samples_passed: int
    notes: str = ""

    @property
    def pass_rate(self):
        if self.samples_tested == 0:
            return None
        return self.samples_passed / self.samples_tested


@dataclass
class Gap:
    control_id: str
    domain: str
    gap_type: str  # "Design" or "Operating effectiveness"
    severity: str
    detail: str
    action: str


def assess_control(test):
    """Gap-assess one control; returns a list of Gap objects (possibly empty)."""
    gaps = []
    if not test.design_documented:
        gaps.append(Gap(
            test.control_id, "", "Design", "High",
            "Control is not documented in policy or procedure.",
            "Document the control, its owner and its operating frequency."))
        return gaps
    rate = test.pass_rate
    if rate is None:
        gaps.append(Gap(
            test.control_id, "", "Operating effectiveness", "Moderate",
            "No test samples were selected, so effectiveness is unproven.",
            "Select a test sample and evidence the control operation."))
    elif rate < 0.80:
        gaps.append(Gap(
            test.control_id, "", "Operating effectiveness", "Critical",
            "Only %d of %d samples passed (%.0f%%)." % (
                test.samples_passed, test.samples_tested, rate * 100),
            "Remediate the failing population and re-test a fresh sample."))
    elif rate < 0.95:
        gaps.append(Gap(
            test.control_id, "", "Operating effectiveness", "Moderate",
            "%d of %d samples passed (%.0f%%); exceptions need follow-up." % (
                test.samples_passed, test.samples_tested, rate * 100),
            "Clear the exceptions and confirm the fix in the next cycle."))
    return gaps


def gap_assessment(tests, control_lookup):
    """Run a full gap assessment; returns (gaps, clean_controls)."""
    gaps, clean = [], []
    for test in tests:
        control = control_lookup(test.control_id)
        found = assess_control(test)
        for gap in found:
            gap.domain = control.domain
            gaps.append(gap)
        if not found:
            clean.append(control)
    gaps.sort(key=lambda g: (-SEVERITY_ORDER[g.severity], g.control_id))
    return gaps, clean
