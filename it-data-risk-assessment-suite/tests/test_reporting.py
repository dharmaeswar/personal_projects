from datetime import date

from risk_assessment.assess import Assessment
from risk_assessment.gap import Gap
from risk_assessment.issues import Issue
from risk_assessment.monitoring import MonitoringAlert
from risk_assessment.reporting import build_report, gap_counts, rating_counts

TODAY = date(2026, 11, 29)


def test_rating_counts():
    assessments = [
        Assessment("cyber security", "A", 5, 5, "Ineffective"),
        Assessment("cyber security", "B", 2, 2, "Effective"),
        Assessment("data quality", "C", 3, 3, "Partially Effective"),
    ]
    counts = rating_counts(assessments)
    assert counts == {"Low": 1, "Moderate": 1, "High": 0, "Critical": 1}


def test_gap_counts():
    gaps = [
        Gap("CY-01", "cyber security", "Operating effectiveness",
            "Critical", "d", "a"),
        Gap("AC-02", "application development", "Operating effectiveness",
            "Moderate", "d", "a"),
        Gap("EA-01", "enterprise architecture", "Design", "High", "d", "a"),
    ]
    assert gap_counts(gaps) == {"Critical": 1, "Moderate": 1, "High": 1}


def test_build_report_contains_all_sections():
    assessments = [Assessment("cyber security", "Ransomware risk", 4, 5,
                              "Largely Effective")]
    gaps = [Gap("CY-01", "cyber security", "Operating effectiveness",
                "Critical", "Only 9 of 12 samples passed (75%).",
                "Remediate and re-test.")]
    alerts = [MonitoringAlert("KRI-01", "Breach",
                              "Patch overdue latest 6.20 vs threshold 5.00")]
    issues = [Issue("ISS-01", "Patch backlog", "High", "Cyber Security",
                    date(2026, 11, 15), "In Progress")]
    report = build_report(assessments, gaps, alerts, issues, TODAY,
                          "IT and Data Risk Assessment — Executive Report")
    assert "Residual risk by rating: Low 0, Moderate 1, High 0, Critical 0" in report
    assert "[Moderate] Ransomware risk" in report
    assert "[Critical] CY-01" in report
    assert "Continuous monitoring alerts (1)" in report
    assert "Open issues: 1 (1 overdue as of 2026-11-29)" in report
    assert "14 days overdue" in report
