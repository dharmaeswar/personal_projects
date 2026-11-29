"""API validation pipeline: contract checks and cross-version
compatibility for hosted model endpoints.

The pipeline checks every response against the API contract (required
fields, types, latency budget, error shape) and compares a candidate
version's contract with the version it would replace, flagging breaking
changes before they reach production.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ApiContract:
    """The versioned contract of one model endpoint."""

    model_id: str
    version: str
    required_fields: list = field(default_factory=lambda: ["id", "choices", "usage"])
    max_latency_ms: int = 500
    removed_fields: list = field(default_factory=list)
    renamed_fields: dict = field(default_factory=dict)


@dataclass
class ApiCheck:
    check: str
    passed: bool
    detail: str


def validate_response(contract: ApiContract, response: dict) -> list[ApiCheck]:
    """Check one API response against its contract."""
    checks = []
    missing = [f for f in contract.required_fields if f not in response]
    checks.append(ApiCheck(
        "required-fields", not missing,
        "all required fields present" if not missing
        else f"missing fields: {', '.join(missing)}"))
    latency = response.get("latency_ms", 0)
    checks.append(ApiCheck(
        "latency-budget", latency <= contract.max_latency_ms,
        f"latency {latency}ms within {contract.max_latency_ms}ms budget"
        if latency <= contract.max_latency_ms
        else f"latency {latency}ms exceeds {contract.max_latency_ms}ms budget"))
    choices = response.get("choices")
    checks.append(ApiCheck(
        "choices-shape", isinstance(choices, list) and len(choices) > 0,
        "choices is a non-empty list" if isinstance(choices, list) and choices
        else "choices missing or empty"))
    error = response.get("error")
    checks.append(ApiCheck(
        "error-shape", error is None or isinstance(error, dict),
        "no error, or error is a structured object"))
    return checks


def check_compatibility(old: ApiContract, new: ApiContract) -> list[ApiCheck]:
    """Compare a candidate contract with the version it would replace.

    A removed required field or a renamed field without an alias is a
    breaking change: clients built against the old contract fail.
    """
    checks = []
    removed = [f for f in old.required_fields if f in new.removed_fields]
    checks.append(ApiCheck(
        "no-removed-required-fields", not removed,
        "no required fields removed" if not removed
        else f"breaking: removed required fields {', '.join(removed)}"))
    renamed = [f for f in old.required_fields if f in new.renamed_fields]
    checks.append(ApiCheck(
        "no-unaliased-renames", not renamed,
        "no required fields renamed" if not renamed
        else f"breaking: renamed fields {', '.join(renamed)}"))
    added = [f for f in new.required_fields if f not in old.required_fields]
    checks.append(ApiCheck(
        "new-required-fields", not added,
        "no new required fields" if not added
        else f"new required fields {', '.join(added)} (clients must send them)"))
    return checks


def run_api_validation(contract: ApiContract, responses: list[dict],
                       previous: ApiContract | None = None) -> dict:
    """Validate a batch of responses and, when given, the previous contract."""
    all_checks: list[ApiCheck] = []
    for response in responses:
        all_checks.extend(validate_response(contract, response))
    if previous is not None:
        all_checks.extend(check_compatibility(previous, contract))
    failed = [c for c in all_checks if not c.passed]
    return {
        "model_id": contract.model_id,
        "version": contract.version,
        "total_checks": len(all_checks),
        "passed": len(all_checks) - len(failed),
        "failed": [{"check": c.check, "detail": c.detail} for c in failed],
    }
