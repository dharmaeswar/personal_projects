"""Post-issue experience: did the issued book behave as priced?

Two checks a monitoring pack always carries:

* Actual-to-expected (A/E) claims: observed first-year claims against
  the claims the model implied (expected = sum of the model's
  per-applicant claim probability, approximated from the risk score).
  A/E far from 1.0 means the risk classification is mis-calibrated.
* Lapse by decision class: rated policies lapse faster than standard
  ones in most books; a lapse rate that flips that order is a finding.
"""
from __future__ import annotations

from .data import Application

AE_WARN_LOW = 0.80
AE_WARN_HIGH = 1.25


def expected_claims(book: list[Application]) -> float:
    """Expected first-year claims implied by the model's risk scores.

    The generator's claim probability is ``true_risk * 0.05`` — the
    pre-adjustment risk, so a biased or drifted score shows up here as
    mis-calibration instead of being hidden. Hand-built applications
    without a true risk fall back to their risk score.
    """
    return round(sum((a.true_risk or a.risk_score) * 0.05 for a in book), 2)


def actual_to_expected(book: list[Application]) -> dict:
    observed = sum(1 for a in book if a.claim_first_year)
    expected = expected_claims(book)
    ae = round(observed / expected, 3) if expected else None
    flag = "pass"
    if ae is not None and (ae < AE_WARN_LOW or ae > AE_WARN_HIGH):
        flag = "review"
    return {
        "observed_claims": observed,
        "expected_claims": expected,
        "ae_ratio": ae,
        "flag": flag,
    }


def lapse_by_decision(book: list[Application]) -> dict[str, dict]:
    """First-year lapse rate per underwriting decision class."""
    out: dict[str, dict] = {}
    for decision in ("approve-standard", "approve-rated", "decline"):
        members = [a for a in book if a.decision == decision]
        if not members:
            continue
        lapsed = sum(1 for a in members if a.lapsed_first_year)
        out[decision] = {
            "n": len(members),
            "lapse_rate": round(lapsed / len(members), 4),
        }
    return out


def early_claim_rate(book: list[Application]) -> dict:
    """First-year claim rate overall and per decision class."""
    overall = round(
        sum(1 for a in book if a.claim_first_year) / max(len(book), 1), 4)
    by_class = {}
    for decision in ("approve-standard", "approve-rated"):
        members = [a for a in book if a.decision == decision]
        if members:
            by_class[decision] = round(
                sum(1 for a in members if a.claim_first_year) / len(members), 4)
    return {"overall": overall, "by_decision": by_class}
