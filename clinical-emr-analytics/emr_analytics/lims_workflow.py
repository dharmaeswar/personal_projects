"""LIMS/LIS workflow demo over synthetic genetic-test accessions.

Models the software side of a laboratory information system: an accession
moves through a strict state machine (received -> in_lab -> resulted ->
reviewed -> released, with quarantine from any pre-release state), genetic
results are validated before they can attach, every transition is written
to an audit trail, and released results render as JSON REST payloads.
All data is synthetic; no real patient or laboratory data is used.
"""
from __future__ import annotations

from dataclasses import dataclass, field

STATES = ("received", "in_lab", "resulted", "reviewed", "released", "quarantined")
TRANSITIONS = {
    "received": {"in_lab", "quarantined"},
    "in_lab": {"resulted", "quarantined"},
    "resulted": {"reviewed", "quarantined"},
    "reviewed": {"released", "quarantined"},
    "quarantined": {"in_lab"},
    "released": set(),
}
VALID_CALLS = {"positive", "negative", "inconclusive"}
GENE_PANELS = {"BRCA1", "BRCA2", "CFTR", "HBB", "APOE"}


@dataclass
class Accession:
    accession_id: str
    panel: str
    state: str = "received"
    result: dict | None = None
    audit: list[dict] = field(default_factory=list)

    def transition(self, to_state: str, actor: str) -> None:
        if to_state not in TRANSITIONS[self.state]:
            raise ValueError(f"illegal transition {self.state} -> {to_state}")
        if to_state == "resulted" and self.result is None:
            raise ValueError("cannot result an accession with no result attached")
        if to_state == "released" and self.result["call"] == "inconclusive":
            raise ValueError("inconclusive results need retest, not release")
        self.audit.append({"from": self.state, "to": to_state, "actor": actor})
        self.state = to_state

    def attach_result(self, result: dict) -> None:
        errors = validate_result(self.panel, result)
        if errors:
            raise ValueError("; ".join(errors))
        self.result = result


def validate_result(panel: str, result: dict) -> list[str]:
    errors = []
    if panel not in GENE_PANELS:
        errors.append(f"unknown panel {panel}")
    if result.get("call") not in VALID_CALLS:
        errors.append("call must be positive, negative, or inconclusive")
    coverage = result.get("coverage_x")
    if not isinstance(coverage, (int, float)) or coverage < 30:
        errors.append("coverage_x must be at least 30x")
    vaf = result.get("variant_allele_fraction")
    if result.get("call") == "positive" and not (isinstance(vaf, (int, float)) and 0 < vaf <= 1):
        errors.append("positive call needs variant_allele_fraction in (0, 1]")
    if result.get("call") == "negative" and vaf not in (None, 0, 0.0):
        errors.append("negative call must not carry a variant fraction")
    return errors


def release_payload(accession: Accession) -> dict:
    """JSON REST payload for a released result; refuses unreleased rows."""
    if accession.state != "released":
        raise ValueError("only released accessions produce a payload")
    return {
        "accession_id": accession.accession_id,
        "panel": accession.panel,
        "call": accession.result["call"],
        "coverage_x": accession.result["coverage_x"],
        "variant_allele_fraction": accession.result.get("variant_allele_fraction"),
        "audit_events": len(accession.audit),
    }


def board_summary(accessions: list[Accession]) -> dict:
    counts = {state: 0 for state in STATES}
    for acc in accessions:
        counts[acc.state] += 1
    total = len(accessions)
    return {
        "total": total,
        "by_state": counts,
        "release_rate": round(counts["released"] / total, 4) if total else 0.0,
    }
