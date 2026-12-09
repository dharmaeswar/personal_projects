"""Compliance scan: PII and confidentiality flags over research outputs.

Pattern-based checks only — email, phone, SSN-like numbers, and markers
for privileged or litigation-held material. A finding blocks the brief's
compliance gate until a human clears it; the scan never edits content.
"""

import re

PII_PATTERNS = {
    "email": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "phone": re.compile(r"\b\d{3}[-. ]\d{3}[-. ]\d{4}\b"),
    "ssn": re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
}

CONFIDENTIAL_MARKERS = (
    "attorney-client",
    "work product",
    "litigation hold",
    "privileged",
)


def scan_text(text, source):
    """Scan one text; returns a list of findings (possibly empty)."""
    findings = []
    for kind, pattern in PII_PATTERNS.items():
        for match in pattern.finditer(text):
            findings.append({
                "source": source, "kind": kind, "severity": "critical",
                "detail": f"{kind} pattern found: {match.group(0)}",
            })
    lowered = text.lower()
    for marker in CONFIDENTIAL_MARKERS:
        if marker in lowered:
            findings.append({
                "source": source, "kind": "confidentiality", "severity": "warning",
                "detail": f"confidentiality marker present: '{marker}'",
            })
    return findings


def scan_brief(brief_text, disclosures):
    """Scan the brief and every disclosure note; returns findings + verdict."""
    findings = scan_text(brief_text, source="filing-brief")
    for d in disclosures:
        findings.extend(scan_text(d.get("notes", ""), source=d["disclosure_id"]))
    critical = [f for f in findings if f["severity"] == "critical"]
    return {"findings": findings, "critical_count": len(critical),
            "verdict": "FAIL" if critical else "PASS"}
