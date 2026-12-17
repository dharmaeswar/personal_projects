"""Deterministic EngOps release gate.

Blocks a release when error budget, validation, or rollback evidence is weak.
Unknown evidence blocks; it is never treated as a pass.
"""
from dataclasses import dataclass

@dataclass(frozen=True)
class ReleaseEvidence:
    error_rate: float
    validation_passed: bool
    rollback_ready: bool
    customer_impact_known: bool

def evaluate_release(e: ReleaseEvidence) -> dict:
    reasons = []
    if e.error_rate > 0.01:
        reasons.append("error_rate_above_1_percent")
    if not e.validation_passed:
        reasons.append("validation_not_passed")
    if not e.rollback_ready:
        reasons.append("rollback_not_ready")
    if not e.customer_impact_known:
        reasons.append("customer_impact_unknown")
    return {"decision": "block" if reasons else "allow", "reasons": reasons}
