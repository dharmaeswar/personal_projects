"""Discrepancy investigation agent: reconcile conflicting extracted values.

The extraction stage recovers the same field from several sources — a
table in one document, a paragraph in another, a reference-data feed —
and the sources do not always agree. This agent investigates each
conflict the way a data engineer would: gather the evidence for every
candidate value, weigh it by source authority and extraction
confidence, and either resolve the conflict with a named reason or
escalate it for human review.

Rules (deliberately conservative — a wrong auto-resolution is worse
than a review queue entry):
- All sources agree: resolved, no review.
- One candidate comes from a table (the authoritative source for money
  fields) with confidence >= 0.90 and beats every other candidate by
  >= 0.10: auto-resolve to the table value.
- Otherwise, if the top two candidates are within 0.10 confidence of
  each other, or the best confidence is below 0.80: escalate for
  human review.
- Money-field conflicts are material when the values differ by more
  than 1%: a material conflict is never auto-resolved on a paragraph
  source alone.

Every decision records full source traceability — document id, source
block, source type and confidence for each candidate — plus the
reasoning steps, in an append-only audit trail.
"""

from __future__ import annotations

import re

_MONEY = re.compile(r"\$([0-9]{1,3}(?:,[0-9]{3})*(?:\.[0-9]{2})?)")


class Evidence:
    """One candidate value for a field, with its provenance."""

    def __init__(self, doc_id, field, value, confidence, source_block,
                 source_type="paragraph"):
        self.doc_id = doc_id
        self.field = field
        self.value = value
        self.confidence = confidence
        self.source_block = source_block
        self.source_type = source_type  # "table" | "paragraph" | "reference_feed"

    def to_dict(self):
        return {"doc_id": self.doc_id, "field": self.field,
                "value": self.value, "confidence": round(self.confidence, 3),
                "source_block": self.source_block,
                "source_type": self.source_type}


def _money_number(value):
    """Parse '$1,234.56' -> 1234.56, or None when not a money value."""
    m = _MONEY.search(str(value))
    if not m:
        return None
    return float(m.group(1).replace(",", ""))


def is_material_conflict(field, values):
    """True when money values for one field differ by more than 1%."""
    numbers = [_money_number(v) for v in values]
    if any(n is None for n in numbers) or len(numbers) < 2:
        return False
    hi, lo = max(numbers), min(numbers)
    if lo == 0:
        return hi != 0
    return (hi - lo) / lo > 0.01


class DiscrepancyCase:
    """The agent's verdict for one field conflict."""

    def __init__(self, field, evidences, decision, chosen_value, reason,
                 steps, needs_review):
        self.field = field
        self.evidences = evidences
        self.decision = decision  # "agree" | "auto_resolved" | "escalated"
        self.chosen_value = chosen_value
        self.reason = reason
        self.steps = steps  # reasoning trace, in order
        self.needs_review = needs_review

    def to_dict(self):
        return {"field": self.field,
                "decision": self.decision,
                "chosen_value": self.chosen_value,
                "reason": self.reason,
                "needs_review": self.needs_review,
                "steps": self.steps,
                "evidence": [e.to_dict() for e in self.evidences]}


def investigate(field, evidences):
    """Investigate one field's conflicting evidences. Returns DiscrepancyCase."""
    steps = [f"collected {len(evidences)} evidence item(s) for '{field}'"]
    if not evidences:
        return DiscrepancyCase(field, evidences, "escalated", None,
                               "no evidence to reconcile", steps, True)
    values = {e.value for e in evidences}
    if len(values) == 1:
        best = max(evidences, key=lambda e: e.confidence)
        steps.append(f"all sources agree on {best.value!r} "
                     f"(best confidence {best.confidence:.2f} from "
                     f"{best.doc_id}/{best.source_block})")
        return DiscrepancyCase(field, evidences, "agree", best.value,
                               "all sources agree", steps, False)

    ranked = sorted(evidences, key=lambda e: e.confidence, reverse=True)
    top, second = ranked[0], ranked[1]
    steps.append(f"conflict: {len(values)} distinct values; "
                 f"top {top.value!r} ({top.confidence:.2f}, "
                 f"{top.source_type} {top.doc_id}/{top.source_block}) vs "
                 f"{second.value!r} ({second.confidence:.2f}, "
                 f"{second.source_type})")
    material = is_material_conflict(field, values)
    if material:
        steps.append("conflict is material (>1% on a money field)")

    gap = top.confidence - second.confidence
    table_authoritative = (top.source_type == "table"
                           and top.confidence >= 0.90 and gap >= 0.10)
    if table_authoritative and not (material and top.source_type != "table"):
        steps.append(f"auto-resolved: table is authoritative for money "
                     f"fields and leads by {gap:.2f}")
        return DiscrepancyCase(field, evidences, "auto_resolved", top.value,
                               "table source authoritative with a clear "
                               "confidence lead", steps, False)
    if top.confidence < 0.80:
        steps.append(f"escalated: best confidence {top.confidence:.2f} "
                     f"is below the 0.80 auto-resolve floor")
    elif gap < 0.10:
        steps.append(f"escalated: confidence gap {gap:.2f} is under 0.10 "
                     f"— too close to call")
    elif material:
        steps.append("escalated: material money conflict with no "
                     "authoritative table source")
    else:
        steps.append(f"auto-resolved: top candidate leads by {gap:.2f} "
                     f"at confidence {top.confidence:.2f}")
        return DiscrepancyCase(field, evidences, "auto_resolved", top.value,
                               "clear confidence lead, non-material",
                               steps, False)
    return DiscrepancyCase(field, evidences, "escalated", None,
                           "needs human review: " + steps[-1], steps, True)


class AuditTrail:
    """Append-only log of discrepancy decisions, for traceability."""

    def __init__(self):
        self.entries = []

    def record(self, case):
        self.entries.append({"field": case.field,
                             "decision": case.decision,
                             "chosen_value": case.chosen_value,
                             "needs_review": case.needs_review,
                             "evidence": [e.to_dict()
                                          for e in case.evidences]})

    def review_queue(self):
        return [e for e in self.entries if e["needs_review"]]

    def summary(self):
        total = len(self.entries)
        auto = sum(1 for e in self.entries
                   if e["decision"] == "auto_resolved")
        agree = sum(1 for e in self.entries if e["decision"] == "agree")
        esc = sum(1 for e in self.entries if e["needs_review"])
        return {"cases": total, "agreed": agree, "auto_resolved": auto,
                "escalated": esc}


def reconcile_reference_data(field_evidences):
    """Run the agent over {field: [Evidence, ...]}. Returns (cases, trail)."""
    trail = AuditTrail()
    cases = {}
    for field, evidences in field_evidences.items():
        case = investigate(field, evidences)
        trail.record(case)
        cases[field] = case
    return cases, trail
