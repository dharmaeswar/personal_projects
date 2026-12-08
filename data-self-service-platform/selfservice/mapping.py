"""LLM-assisted field mapping, with guardrails and an evaluation framework.

The suggester scores each source field against every target field on three
signals — name similarity, type compatibility, and a synonym dictionary —
and returns the best candidate with a confidence. This is the deterministic
local stand-in for an LLM call: ``suggest_mappings`` is the seam where a
live LLM prompt would plug in (same inputs, same outputs), but no live LLM
is called here.

Guardrails (enforced in :func:`apply_guardrails`):
- confidence >= 0.80: auto-apply.
- 0.50 <= confidence < 0.80: suggest only, human review required.
- confidence < 0.50: no mapping; the field is flagged unmapped.
- any target field marked PII is never auto-applied, whatever the score.
"""

from __future__ import annotations

import difflib
import re

from .models import FieldType, MappingSuggestion, SourceField, TargetField

AUTO_APPLY_THRESHOLD = 0.80
REVIEW_THRESHOLD = 0.50

# Synonyms the scorer knows: source-side spellings seen in client files.
SYNONYMS: dict[str, list[str]] = {
    "client_id": ["cust_id", "customerid", "customer_id", "clientid", "acct_id", "account_id"],
    "client_name": ["cust_name", "customer_name", "name", "full_name", "clientname"],
    "date_of_birth": ["dob", "birth_date", "birthdate"],
    "email": ["email_address", "e_mail", "emailaddress", "contact_email"],
    "phone": ["phone_number", "telephone", "mobile", "cell"],
    "postal_code": ["zip", "zipcode", "zip_code", "postcode"],
    "enrollment_date": ["enroll_date", "start_date", "effective_date", "member_since"],
    "premium_amount": ["premium", "monthly_premium", "amount", "premium_amt"],
    "plan_code": ["plan", "plan_id", "product_code", "coverage_code"],
    "state": ["state_code", "province", "region"],
}

# Type compatibility: 1.0 exact, 0.6 compatible (int -> number), 0.0 clash.
TYPE_COMPAT: dict[tuple[FieldType, FieldType], float] = {
    (FieldType.STRING, FieldType.STRING): 1.0,
    (FieldType.INTEGER, FieldType.INTEGER): 1.0,
    (FieldType.NUMBER, FieldType.NUMBER): 1.0,
    (FieldType.BOOLEAN, FieldType.BOOLEAN): 1.0,
    (FieldType.DATE, FieldType.DATE): 1.0,
    (FieldType.INTEGER, FieldType.NUMBER): 0.6,
    (FieldType.NUMBER, FieldType.INTEGER): 0.4,
    (FieldType.DATE, FieldType.STRING): 0.5,
    (FieldType.INTEGER, FieldType.STRING): 0.5,
    (FieldType.NUMBER, FieldType.STRING): 0.5,
    (FieldType.BOOLEAN, FieldType.STRING): 0.5,
}


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


_NORM_SYNONYMS: dict[str, list[str]] = {
    _norm(k): [_norm(v) for v in vs] for k, vs in SYNONYMS.items()
}


def _name_score(source: str, target: str) -> float:
    s, t = _norm(source), _norm(target)
    if s == t:
        return 1.0
    if s in _NORM_SYNONYMS.get(t, []) or t in _NORM_SYNONYMS.get(s, []):
        return 0.95
    return difflib.SequenceMatcher(None, s, t).ratio()


def _type_score(source: FieldType, target: FieldType) -> float:
    if source == target:
        return 1.0
    return TYPE_COMPAT.get((source, target), 0.0)


def suggest_mapping(source: SourceField, targets: list[TargetField]) -> MappingSuggestion:
    """Best target candidate for one source field, with confidence."""
    best: TargetField | None = None
    best_score = 0.0
    best_reason = ""
    for target in targets:
        name = _name_score(source.name, target.name)
        if name < 0.5:
            continue  # type alone must not win a mapping
        typ = _type_score(source.inferred_type, target.field_type)
        score = round(0.65 * name + 0.35 * typ, 3)
        if score > best_score:
            best_score, best = score, target
            best_reason = (
                f"name similarity {name:.2f} + type compatibility {typ:.2f} "
                f"for target '{target.name}'"
            )
    if best is None or best_score < REVIEW_THRESHOLD:
        return MappingSuggestion(
            source_field=source.name,
            target_field=None,
            confidence=round(best_score, 3),
            reason="no target field scored at or above the review threshold",
            needs_review=True,
        )
    return MappingSuggestion(
        source_field=source.name,
        target_field=best.name,
        confidence=best_score,
        reason=best_reason,
        needs_review=best_score < AUTO_APPLY_THRESHOLD or best.pii,
    )


def suggest_mappings(
    sources: list[SourceField], targets: list[TargetField]
) -> list[MappingSuggestion]:
    return [suggest_mapping(s, targets) for s in sources]


def apply_guardrails(
    suggestions: list[MappingSuggestion], targets: list[TargetField]
) -> list[MappingSuggestion]:
    """Decide which suggestions may auto-apply and which need a human."""
    pii = {t.name for t in targets if t.pii}
    out: list[MappingSuggestion] = []
    for s in suggestions:
        s = s.model_copy()
        if s.target_field is None:
            s.auto_applied = False
            s.needs_review = True
        elif s.target_field in pii:
            s.auto_applied = False
            s.needs_review = True
            s.reason += "; PII target — human review required"
        elif s.confidence >= AUTO_APPLY_THRESHOLD:
            s.auto_applied = True
            s.needs_review = False
        else:
            s.auto_applied = False
            s.needs_review = True
        out.append(s)
    return out


def generate_validation_pattern(target: TargetField) -> str | None:
    """Generate a regex validation pattern for a target field.

    The same job an LLM would do in the real product (``generate validation
    patterns``); here it is a deterministic rule per field shape, so the
    pattern is always auditable.
    """
    name = target.name.lower()
    if "email" in name:
        return r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
    if "phone" in name:
        return r"^\+?1?[-.\s]?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}$"
    if "postal" in name or name in {"zip", "zipcode"}:
        return r"^\d{5}(-\d{4})?$"
    if "date" in name or target.field_type is FieldType.DATE:
        return r"^\d{4}-\d{2}-\d{2}$"
    if target.field_type is FieldType.INTEGER:
        return r"^-?\d+$"
    if target.field_type is FieldType.NUMBER:
        return r"^-?\d+(\.\d+)?$"
    return None


def evaluate_mappings(
    suggestions: list[MappingSuggestion], expert: dict[str, str]
) -> dict[str, float]:
    """Score suggestions against an expert-decision dataset.

    Returns precision (of the suggestions that named a target, how many
    matched the expert), recall (of the expert mappings, how many were
    found), and the count of suggestions that need human review.
    """
    predicted = {s.source_field: s.target_field for s in suggestions if s.target_field}
    correct = sum(1 for src, tgt in predicted.items() if expert.get(src) == tgt)
    precision = correct / len(predicted) if predicted else 0.0
    recall = correct / len(expert) if expert else 0.0
    return {
        "precision": round(precision, 3),
        "recall": round(recall, 3),
        "correct": correct,
        "predicted": len(predicted),
        "expert_total": len(expert),
        "needs_review": sum(1 for s in suggestions if s.needs_review),
    }


# The standardized target model every client file maps into.
STANDARD_MODEL: list[TargetField] = [
    TargetField(name="client_id", field_type=FieldType.STRING, required=True,
                description="Client identifier"),
    TargetField(name="client_name", field_type=FieldType.STRING, required=True,
                description="Client full name"),
    TargetField(name="date_of_birth", field_type=FieldType.DATE, pii=True,
                description="Date of birth (PII)"),
    TargetField(name="email", field_type=FieldType.STRING, pii=True,
                description="Contact email (PII)"),
    TargetField(name="phone", field_type=FieldType.STRING, pii=True,
                description="Contact phone (PII)"),
    TargetField(name="postal_code", field_type=FieldType.STRING,
                description="ZIP / postal code"),
    TargetField(name="state", field_type=FieldType.STRING,
                description="US state code"),
    TargetField(name="enrollment_date", field_type=FieldType.DATE,
                description="Enrollment effective date"),
    TargetField(name="premium_amount", field_type=FieldType.NUMBER,
                description="Monthly premium amount"),
    TargetField(name="plan_code", field_type=FieldType.STRING,
                description="Plan / product code"),
]
