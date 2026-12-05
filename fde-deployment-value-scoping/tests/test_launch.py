from fde_scoping.launch import Launch, QACheck


def _launch():
    l = Launch("Pilot")
    l.add_qa_check(QACheck("a", passed=True))
    l.add_qa_check(QACheck("b", passed=False))
    l.add_runbook_step("step 1")
    return l


def test_qa_pass_rate():
    assert _launch().qa_pass_rate == 50.0


def test_not_ready_with_failed_qa():
    assert not _launch().is_ready_to_launch()


def test_ready_when_all_pass():
    l = _launch()
    l.qa_checks[1].passed = True
    assert l.is_ready_to_launch()


def test_adoption_report():
    l = Launch("Pilot")
    l.record_adoption("hours", 40, 52)
    l.record_adoption("rate", 2.0, 3.0, higher_is_better=False)
    rep = l.adoption_report()
    assert rep["hours"]["value_proven"] is True
    assert rep["rate"]["value_proven"] is False
    assert not l.value_proven()


def test_value_proven_when_all_hit():
    l = Launch("Pilot")
    l.record_adoption("hours", 40, 52)
    assert l.value_proven()
