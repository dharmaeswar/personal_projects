"""Control baseline library for IT and Data risk assessments.

A seeded catalogue of technology and data controls mapped to the
regulatory and industry frameworks a bank's second line of defense
works against: FFIEC IT examination guidance, the NIST Cybersecurity
Framework, and GLBA safeguards. Control ids, domains and framework
references are illustrative, not a copy of any institution's control
library.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Control:
    control_id: str
    domain: str
    name: str
    frameworks: tuple
    description: str


CONTROL_BASELINE = [
    Control("AC-01", "application development",
            "Segregation of duties in the SDLC",
            ("FFIEC", "NIST PR.AC-4"),
            "Developers cannot promote their own code to production; "
            "independent review gates each release."),
    Control("AC-02", "application development",
            "Secure code review and testing",
            ("FFIEC", "NIST PR.IP-2"),
            "Static analysis and peer review run on every change before "
            "merge; findings block release until closed."),
    Control("CY-01", "cyber security",
            "Privileged access review",
            ("FFIEC", "NIST PR.AC-1", "GLBA"),
            "Privileged accounts are reviewed quarterly and dormant or "
            "excessive rights are removed."),
    Control("CY-02", "cyber security",
            "Vulnerability patching cadence",
            ("FFIEC", "NIST PR.IP-12"),
            "Critical vulnerabilities are patched within 15 days and high "
            "within 30 days of disclosure."),
    Control("CY-03", "cyber security",
            "Phishing-resistant authentication",
            ("NIST PR.AC-7", "FFIEC"),
            "Multi-factor authentication is required for remote and "
            "privileged access."),
    Control("EA-01", "enterprise architecture",
            "Architecture change approval",
            ("FFIEC", "NIST GV.SC-4"),
            "Material architecture changes pass an architecture review "
            "board before implementation."),
    Control("BC-01", "business continuity and disaster recovery",
            "Recovery testing",
            ("FFIEC", "NIST PR.IP-10"),
            "Critical systems are recovery-tested at least annually and "
            "recovery objectives are evidenced."),
    Control("BC-02", "business continuity and disaster recovery",
            "Backup integrity checks",
            ("FFIEC", "NIST PR.IP-4"),
            "Backups are tested for restorability on a rolling schedule; "
            "failures raise an issue the same day."),
    Control("DG-01", "data governance",
            "Data classification and handling",
            ("GLBA", "NIST PR.DS-1"),
            "Data is classified by sensitivity and handling rules follow "
            "the classification, including encryption at rest."),
    Control("DQ-01", "data quality",
            "Data quality monitoring",
            ("FFIEC", "NIST PR.DS-6"),
            "Completeness, accuracy and timeliness checks run on key data "
            "feeds and breaches are reported to data owners."),
    Control("CM-01", "change management",
            "Production change approval",
            ("FFIEC", "NIST PR.IP-3"),
            "Production changes need documented approval, a rollback plan "
            "and post-implementation review."),
    Control("CM-02", "change management",
            "Emergency change control",
            ("FFIEC", "NIST PR.IP-3"),
            "Emergency changes are approved retrospectively within one "
            "business day and logged for audit."),
]

DOMAINS = sorted({c.domain for c in CONTROL_BASELINE})


def controls_for_domain(domain):
    """Return the baseline controls for one IT/Data domain."""
    return [c for c in CONTROL_BASELINE if c.domain == domain]


def controls_for_framework(framework):
    """Return the baseline controls mapped to one framework."""
    return [c for c in CONTROL_BASELINE
            if any(framework in ref for ref in c.frameworks)]


def get_control(control_id):
    """Look up one control by id; raises KeyError when unknown."""
    for control in CONTROL_BASELINE:
        if control.control_id == control_id:
            return control
    raise KeyError("unknown control id: %s" % control_id)
