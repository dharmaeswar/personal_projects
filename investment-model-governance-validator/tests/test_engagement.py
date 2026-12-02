from datetime import date, timedelta

import pytest

from investment_governance import engagement as eng


def _plan(tier="high", **over):
    base = dict(
        model_name="PD Scorecard v3", model_type="credit", risk_tier=tier
    )
    base.update(over)
    return eng.ValidationPlan(**base)


def _limitation(**over):
    base = dict(
        title="Thin default history for low-default portfolio",
        severity="High",
        detail="Only 14 defaults in the development window.",
        remediation_action="Pool two additional years of default data",
        owner="Model Owner",
        due_date=date(2027, 1, 31),
        status="open",
    )
    base.update(over)
    return eng.Limitation(**base)


def _complete(plan):
    for activity in plan.activities:
        if activity.required:
            activity.status = "complete"
    return plan


def test_high_tier_requires_every_activity():
    plan = _plan("high")
    assert len(plan.activities) == len(eng.ACTIVITY_CATALOG)
    assert all(a.required for a in plan.activities)


def test_low_tier_scopes_out_benchmarking_and_replication():
    plan = _plan("low")
    optional = {a.name for a in plan.activities if not a.required}
    assert optional == {
        "Benchmark against an alternative approach",
        "Replicate key model outputs independently",
    }


def test_medium_tier_scopes_out_replication_only():
    plan = _plan("medium")
    optional = {a.name for a in plan.activities if not a.required}
    assert optional == {"Replicate key model outputs independently"}


def test_plan_rejects_unknown_type_and_tier():
    with pytest.raises(ValueError):
        _plan(model_type="climate")
    with pytest.raises(ValueError):
        _plan(risk_tier="critical")


def test_coverage_counts_required_activities_only():
    plan = _plan("low")
    required = [a for a in plan.activities if a.required]
    required[0].status = "complete"
    assert plan.coverage() == pytest.approx(1 / len(required))
    assert plan.is_complete() is False


def test_completed_plan_has_full_coverage():
    plan = _complete(_plan())
    assert plan.coverage() == 1.0
    assert plan.is_complete() is True
    assert plan.open_activities() == []


def test_required_activity_cannot_be_scoped_out():
    with pytest.raises(ValueError):
        eng.ValidationActivity(
            area="outcomes_analysis",
            name="Perform outcomes analysis and backtesting",
            required=True,
            status="not_applicable",
            justification="n/a",
        )


def test_optional_activity_needs_justification_to_scope_out():
    with pytest.raises(ValueError):
        eng.ValidationActivity(
            area="outcomes_analysis",
            name="Benchmark against an alternative approach",
            required=False,
            status="not_applicable",
        )
    activity = eng.ValidationActivity(
        area="outcomes_analysis",
        name="Benchmark against an alternative approach",
        required=False,
        status="not_applicable",
        justification="No credible challenger model exists for this portfolio",
    )
    assert activity.status == "not_applicable"


def test_limitation_rejects_bad_severity_and_status():
    with pytest.raises(ValueError):
        _limitation(severity="Critical")
    with pytest.raises(ValueError):
        _limitation(status="closed")


def test_overdue_detection_uses_due_date_and_open_status():
    today = date(2026, 12, 2)
    overdue = _limitation(due_date=today - timedelta(days=1))
    not_yet = _limitation(due_date=today + timedelta(days=10))
    closed = _limitation(due_date=today - timedelta(days=30), status="remediated")
    assert eng.overdue_limitations([overdue, not_yet, closed], today) == [overdue]


def test_conclusion_blocked_until_plan_complete():
    plan = _plan()
    assert eng.overall_conclusion(plan, []) == "In Progress"


def test_conclusion_satisfactory_when_complete_and_no_open_limitations():
    plan = _complete(_plan())
    remediated = _limitation(status="remediated")
    assert eng.overall_conclusion(plan, [remediated]) == "Satisfactory"
    assert eng.overall_conclusion(plan, []) == "Satisfactory"


def test_conclusion_capped_by_open_limitation():
    plan = _complete(_plan())
    assert (
        eng.overall_conclusion(plan, [_limitation()])
        == "Satisfactory With Limitations"
    )
    accepted = _limitation(status="accepted_risk")
    assert eng.overall_conclusion(plan, [accepted]) == "Satisfactory"


def test_report_renders_coverage_limitations_and_conclusion():
    plan = _complete(_plan())
    overdue = _limitation(due_date=date(2026, 11, 1))
    report = eng.render_validation_report(plan, [overdue], date(2026, 12, 2))
    assert "Model Validation Report — PD Scorecard v3" in report
    assert "Overall coverage: 100%" in report
    assert "OVERDUE" in report
    assert "Overall conclusion: Satisfactory With Limitations" in report
    for area in (
        "conceptual_soundness",
        "data_quality",
        "outcomes_analysis",
        "implementation",
        "use_and_approvals",
    ):
        assert area in report


def test_report_with_no_limitations():
    plan = _complete(_plan("medium"))
    report = eng.render_validation_report(plan, [], date(2026, 12, 2))
    assert "None identified." in report
    assert report.rstrip().endswith("Overall conclusion: Satisfactory")
