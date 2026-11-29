from datetime import date

from risk_assessment.issues import (close_issue, issue_summary,
                                    overdue_issues, validate_closure, Issue)

TODAY = date(2026, 11, 29)


def _issue(issue_id="I-1", severity="High", due=date(2026, 11, 15),
           status="Open", evidence=""):
    return Issue(issue_id, "Title " + issue_id, severity, "Owner",
                 due, status, evidence)


def test_overdue_detection_and_days():
    issue = _issue()
    assert issue.is_overdue(TODAY)
    assert issue.days_overdue(TODAY) == 14
    assert not _issue(due=date(2026, 12, 5)).is_overdue(TODAY)
    assert not _issue(due=date(2026, 11, 15), status="Closed").is_overdue(TODAY)


def test_close_requires_evidence():
    issue = _issue()
    error = close_issue(issue, "   ")
    assert error is not None
    assert "closure evidence" in error
    assert issue.status == "Open"


def test_close_with_evidence_succeeds():
    issue = _issue()
    assert close_issue(issue, "Re-test passed 25/25, ticket RISK-881.") is None
    assert issue.status == "Closed"
    assert "RISK-881" in issue.closure_evidence


def test_close_twice_is_refused():
    issue = _issue()
    close_issue(issue, "Evidence.")
    error = close_issue(issue, "More evidence.")
    assert error is not None and "already closed" in error


def test_validate_closure_catches_evidence_free_close():
    issue = _issue(status="Closed")
    assert validate_closure(issue) == ["closed without closure evidence"]
    assert validate_closure(_issue(status="Closed", evidence="Ticket 1")) == []
    assert validate_closure(_issue(status="Bogus")) == ["unknown status 'Bogus'"]


def test_overdue_sorted_severity_then_age():
    issues = [
        _issue("I-1", "Moderate", date(2026, 11, 1)),
        _issue("I-2", "Critical", date(2026, 11, 20)),
        _issue("I-3", "High", date(2026, 11, 10)),
        _issue("I-4", "High", date(2026, 11, 28)),
    ]
    assert [i.issue_id for i in overdue_issues(issues, TODAY)] == \
        ["I-2", "I-3", "I-4", "I-1"]


def test_issue_summary_counts():
    issues = [_issue("I-1", status="Open"),
              _issue("I-2", status="In Progress"),
              _issue("I-3", status="Closed"),
              _issue("I-4", status="Pending Validation",
                     due=date(2026, 11, 1))]
    summary = issue_summary(issues, TODAY)
    assert summary["Open"] == 1
    assert summary["Closed"] == 1
    assert summary["Overdue"] == 3
