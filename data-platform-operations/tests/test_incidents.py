from data_platform_operations.incidents import (
    classify_severity,
    match_runbook,
    needs_escalation,
    triage,
)


def _signals(**over):
    base = dict(customers_affected=False, data_stale=False,
                retry_succeeded=False, business_hours=True)
    base.update(over)
    return base


def test_p1_when_customers_blocked():
    assert classify_severity(**_signals(customers_affected=True)) == "P1"


def test_p2_when_data_stale_in_business_hours():
    assert classify_severity(**_signals(data_stale=True)) == "P2"


def test_p3_when_retry_fixed_it():
    assert classify_severity(**_signals(retry_succeeded=True)) == "P3"


def test_p3_for_off_hours_issue():
    assert classify_severity(
        **_signals(business_hours=False, retry_succeeded=False)) == "P3"


def test_runbook_matches_failure_keywords():
    assert match_runbook("Store sales extract failed overnight") == \
        "runbooks/failed-pipeline-run.md"
    assert match_runbook("Loyalty events latency above SLA") == \
        "runbooks/data-latency-breach.md"
    assert match_runbook("Extract is stale again") == "runbooks/stale-extract.md"


def test_unknown_failure_gets_no_runbook():
    assert match_runbook("Dashboard font looks wrong") == ""


def test_triage_escalates_p2_and_unknown_failures():
    inc = triage("INC-1", "Sales extract failed", "alert",
                 affected_pipeline="sales", **_signals(data_stale=True))
    assert inc.severity == "P2"
    assert inc.escalated is True
    unknown = triage("INC-2", "Dashboard font looks wrong", "ticket",
                     **_signals())
    assert unknown.runbook == ""
    assert unknown.escalated is True
    assert any("do not improvise" in n.lower() for n in unknown.notes)


def test_low_severity_known_failure_stays_with_engineer():
    inc = triage("INC-3", "Inventory snapshot slow but completed", "ticket",
                 **_signals(retry_succeeded=True, business_hours=False))
    assert inc.severity == "P3"
    assert inc.escalated is False
