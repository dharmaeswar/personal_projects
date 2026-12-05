from fde_scoping.prd import PRD, SuccessCriterion


def _prd():
    p = PRD("Pilot", "Acme", "Costs are too high.", timeline_weeks=6)
    p.add_scope_item("Build the dashboard")
    p.add_success_criterion(SuccessCriterion("cut time", "hours", 40, "hours", baseline=80))
    return p


def test_shippable_when_complete():
    assert _prd().is_shippable()


def test_empty_problem_not_shippable():
    p = _prd()
    p.problem_statement = "   "
    assert "problem statement is empty" in p.validation_errors()


def test_unmeasurable_criterion_flagged():
    p = _prd()
    p.add_success_criterion(SuccessCriterion("vibes", "vibes", 0, "n/a", baseline=0))
    assert any("not measurable" in e for e in p.validation_errors())


def test_scope_overlap_flagged():
    p = _prd()
    p.out_of_scope.append("Build the dashboard")
    assert any("both in and out of scope" in e for e in p.validation_errors())


def test_criteria_met():
    p = _prd()
    assert p.criteria_met({"hours": 45}) == {"hours": True}
    assert p.criteria_met({"hours": 30}) == {"hours": False}
