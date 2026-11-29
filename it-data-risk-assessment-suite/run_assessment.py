"""End-to-end run: assess IT and Data risks across the seven JD
domains, gap-test the FFIEC / NIST / GLBA control baseline, run
continuous monitoring on KRIs, track issue remediation, and write
the executive report.

All data is synthetic and seeded in code. No real bank, customer,
or control data is used.
"""

from datetime import date

from risk_assessment.assess import Assessment, assess_domain
from risk_assessment.controls import get_control
from risk_assessment.gap import ControlTest, gap_assessment
from risk_assessment.issues import Issue, close_issue, overdue_issues
from risk_assessment.monitoring import KRI, monitor
from risk_assessment.reporting import build_report

TODAY = date(2026, 11, 29)

RISKS = [
    Assessment("cyber security", "Ransomware via unpatched internet-facing service",
               4, 5, "Largely Effective", ("CY-02", "CY-03")),
    Assessment("application development", "Untested change reaches production",
               3, 4, "Partially Effective", ("AC-01", "AC-02", "CM-01")),
    Assessment("data governance", "Customer data exposed through misclassified dataset",
               3, 5, "Partially Effective", ("DG-01", "DQ-01")),
    Assessment("business continuity and disaster recovery",
               "Critical system fails recovery objective after outage",
               2, 5, "Largely Effective", ("BC-01", "BC-02")),
    Assessment("change management", "Emergency change bypasses approval and breaks a feed",
               3, 3, "Effective", ("CM-01", "CM-02")),
    Assessment("enterprise architecture", "Shadow integration bypasses architecture review",
               3, 3, "Partially Effective", ("EA-01",)),
    Assessment("data quality", "Bad reference data flows into regulatory reporting",
               4, 4, "Partially Effective", ("DQ-01",)),
    Assessment("cyber security", "Excess privileged access abused by a compromised account",
               3, 5, "Largely Effective", ("CY-01", "CY-03")),
]

CONTROL_TESTS = [
    ControlTest("AC-01", True, 25, 25),
    ControlTest("AC-02", True, 20, 17),
    ControlTest("CY-01", True, 12, 9),
    ControlTest("CY-02", True, 40, 38),
    ControlTest("CY-03", True, 30, 30),
    ControlTest("EA-01", False, 0, 0, "No architecture review board minutes on file."),
    ControlTest("BC-01", True, 6, 6),
    ControlTest("BC-02", True, 10, 8),
    ControlTest("DG-01", True, 15, 15),
    ControlTest("DQ-01", True, 22, 19),
    ControlTest("CM-01", True, 28, 26),
    ControlTest("CM-02", True, 5, 3),
]

KRIS = [
    KRI("KRI-01", "Critical vulnerabilities past patch deadline (%)",
        "cyber security", 5.0, "high-is-bad", [2.1, 3.4, 4.8, 6.2]),
    KRI("KRI-02", "Production changes without approval (%)",
        "change management", 2.0, "high-is-bad", [0.5, 0.8, 1.1, 1.4]),
    KRI("KRI-03", "Data quality checks passing (%)",
        "data quality", 95.0, "low-is-bad", [98.2, 97.5, 96.8, 96.1]),
    KRI("KRI-04", "Privileged accounts reviewed on time (%)",
        "cyber security", 90.0, "low-is-bad", [92.0, 91.0, 89.0, 88.0]),
]

ISSUES = [
    Issue("ISS-01", "Patch backlog for internet-facing services", "High",
          "Cyber Security", date(2026, 11, 15), "In Progress"),
    Issue("ISS-02", "Architecture review board not minuted", "High",
          "Enterprise Architecture", date(2026, 11, 20), "Open"),
    Issue("ISS-03", "Emergency change CM-02 exceptions not cleared", "Moderate",
          "Change Management", date(2026, 11, 28), "Open"),
    Issue("ISS-04", "Backup restore test failed for one system", "Moderate",
          "Infrastructure", date(2026, 12, 5), "In Progress"),
    Issue("ISS-05", "Data quality exceptions on reference feed", "Low",
          "Data Governance", date(2026, 10, 30), "Pending Validation",
          "Re-test passed 22/22 on 2026-11-27; evidence ticket DQ-4417."),
]


def main():
    assessments, skipped = [], []
    for domain in sorted({r.domain for r in RISKS}):
        done, bad = assess_domain(domain, [r for r in RISKS if r.domain == domain])
        assessments.extend(done)
        skipped.extend(bad)
    gaps, clean = gap_assessment(CONTROL_TESTS, get_control)
    alerts = monitor(KRIS)
    close_issue(ISSUES[4], ISSUES[4].closure_evidence)
    report = build_report(assessments, gaps, alerts, ISSUES, TODAY,
                          "IT and Data Risk Assessment — Executive Report")
    with open("risk_report.txt", "w") as handle:
        handle.write(report)
    print(report)
    print("Assessed risks: %d (skipped %d)" % (len(assessments), len(skipped)))
    print("Control gaps: %d; clean controls: %d" % (len(gaps), len(clean)))
    print("Monitoring alerts: %d" % len(alerts))
    print("Overdue issues: %d" % len(overdue_issues(ISSUES, TODAY)))


if __name__ == "__main__":
    main()
