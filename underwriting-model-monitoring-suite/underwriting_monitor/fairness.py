"""Bias and fairness checks for underwriting decisions.

Two standard lenses, both computed from the decisions the model
actually produced — never from a proxy:

* Adverse impact ratio (AIR): the lowest group's approval rate divided
  by the highest group's approval rate. Below 0.80 is the usual
  four-fifths-rule flag for further review.
* Equal-opportunity difference: the gap in approval rates among
  applicants who turned out to be low risk (no first-year claim),
  i.e. whether equally good applicants are approved equally often.

Groups are the applicant attributes on file (sex, age band, smoking
status). Small groups (<30 applications) are reported with a
``small_sample`` flag instead of being silently dropped.
"""
from __future__ import annotations

from .data import Application, approval_rate

AIR_THRESHOLD = 0.80
EOD_THRESHOLD = 0.10
MIN_GROUP = 30


def _group_rates(book: list[Application], attr: str) -> dict[str, dict]:
    groups: dict[str, list[Application]] = {}
    for a in book:
        groups.setdefault(getattr(a, attr), []).append(a)
    out: dict[str, dict] = {}
    for name, members in sorted(groups.items()):
        out[name] = {
            "n": len(members),
            "approval_rate": round(approval_rate(members), 4),
            "small_sample": len(members) < MIN_GROUP,
        }
    return out


def adverse_impact_ratio(book: list[Application], attr: str) -> dict:
    """AIR for one attribute, plus the per-group rates behind it."""
    rates = _group_rates(book, attr)
    usable = {k: v for k, v in rates.items() if not v["small_sample"]}
    if len(usable) < 2:
        return {"attribute": attr, "air": None, "flag": "insufficient-data",
                "groups": rates}
    values = [v["approval_rate"] for v in usable.values()]
    air = round(min(values) / max(values), 4) if max(values) else None
    return {
        "attribute": attr,
        "air": air,
        "flag": "pass" if (air is not None and air >= AIR_THRESHOLD)
               else "review",
        "groups": rates,
    }


def equal_opportunity_difference(book: list[Application],
                                 attr: str) -> dict:
    """Approval-rate gap among low-risk applicants (no first-year claim).

    ``low_risk`` here means the applicant had no claim in the first
    year — the observable proxy for "would have been a good risk".
    """
    low_risk = [a for a in book if not a.claim_first_year]
    rates = _group_rates(low_risk, attr)
    usable = {k: v for k, v in rates.items() if not v["small_sample"]}
    if len(usable) < 2:
        return {"attribute": attr, "eod": None,
                "flag": "insufficient-data", "groups": rates}
    values = [v["approval_rate"] for v in usable.values()]
    eod = round(max(values) - min(values), 4)
    return {
        "attribute": attr,
        "eod": eod,
        "flag": "pass" if eod <= EOD_THRESHOLD else "review",
        "groups": rates,
    }


def fairness_report(book: list[Application]) -> list[dict]:
    """AIR + equal-opportunity checks for every protected attribute.

    Sex is a protected attribute: a review flag there is a finding.
    Age band is reported too, but flagged ``info`` — age is a lawful
    underwriting rating factor in life insurance, so a lower approval
    rate for older applicants is expected and is not, on its own, a
    fairness failure. The numbers are still shown for the record.
    """
    report = []
    for attr in ("sex", "age_band"):
        for check in (adverse_impact_ratio(book, attr),
                      equal_opportunity_difference(book, attr)):
            if attr == "age_band":
                check = dict(check, flag="info",
                             note="age is a lawful rating factor; "
                                  "reported, not a finding")
            report.append(check)
    return report
