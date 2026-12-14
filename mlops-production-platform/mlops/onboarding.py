"""Configuration-driven model onboarding and R-to-Python parity checks.

Added Dec 14, 2026 for the New York Life Senior Associate, MLOps
Engineer role (Req 95514): onboard predictive models onto a managed
inference platform (Amazon SageMaker in that posting) from a declarative
spec instead of model-specific code, and prove a modernized Python
workflow reproduces the R workflow it replaces before cutover.

Everything here is modelled in-process: the spec mirrors the fields a
SageMaker onboarding needs (runtime, data inputs/outputs, batch vs
real-time inference, readiness criteria) and is validated locally. No
AWS account, SageMaker endpoint, or R runtime is touched, and no real
model or company data is used.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

INFERENCE_MODES = ("batch", "realtime")
SUPPORTED_RUNTIMES = ("python3.11", "python3.12")
FIELD_TYPES = ("float", "int", "str", "bool")


@dataclass
class FieldSpec:
    name: str
    type: str
    required: bool = True
    min_value: float | None = None
    max_value: float | None = None


@dataclass
class OnboardingSpec:
    """One declarative spec per model: the whole onboarding contract."""

    model_name: str
    version: str
    runtime: str
    artifact_uri: str
    inputs: list[FieldSpec]
    outputs: list[FieldSpec]
    inference_mode: str = "batch"
    schedule: str = ""            # cron-like, required for batch
    instance_type: str = ""       # required for realtime
    min_auc: float = 0.0          # production-readiness floor
    max_null_rate: float = 0.05   # data-quality gate on inputs
    owner: str = ""
    tags: dict = field(default_factory=dict)


def validate_spec(spec: OnboardingSpec) -> list[str]:
    """Return every readiness problem with the spec ([] means ready)."""
    problems: list[str] = []
    if not spec.model_name.strip():
        problems.append("model_name is empty")
    if not spec.version.strip():
        problems.append("version is empty")
    if spec.runtime not in SUPPORTED_RUNTIMES:
        problems.append(f"unsupported runtime {spec.runtime!r}")
    if not spec.artifact_uri.startswith("s3://"):
        problems.append("artifact_uri must be an s3:// URI")
    if spec.inference_mode not in INFERENCE_MODES:
        problems.append(f"inference_mode must be one of {INFERENCE_MODES}")
    if spec.inference_mode == "batch" and not spec.schedule.strip():
        problems.append("batch inference needs a schedule")
    if spec.inference_mode == "realtime" and not spec.instance_type.strip():
        problems.append("realtime inference needs an instance_type")
    if not spec.inputs:
        problems.append("no input fields declared")
    if not spec.outputs:
        problems.append("no output fields declared")
    for label, fields in (("input", spec.inputs), ("output", spec.outputs)):
        names = [f.name for f in fields]
        if len(names) != len(set(names)):
            problems.append(f"duplicate {label} field names")
        for f in fields:
            if f.type not in FIELD_TYPES:
                problems.append(f"{label} field {f.name!r}: bad type {f.type!r}")
            if (f.min_value is not None and f.max_value is not None
                    and f.min_value > f.max_value):
                problems.append(f"{label} field {f.name!r}: min > max")
    if not 0.0 <= spec.min_auc <= 1.0:
        problems.append("min_auc must be within [0, 1]")
    if not 0.0 <= spec.max_null_rate <= 1.0:
        problems.append("max_null_rate must be within [0, 1]")
    if not spec.owner.strip():
        problems.append("owner is empty (lifecycle needs a named owner)")
    return problems


def check_batch(spec: OnboardingSpec, rows: list[dict]) -> dict:
    """Data-quality gate for one inference batch against the spec.

    Flags missing required fields, wrong types, out-of-range values and
    a null rate above the spec's ceiling, so a bad enterprise-data feed
    stops before scoring instead of producing silent garbage scores.
    """
    if not rows:
        return {"passed": False, "rows": 0, "reasons": ["empty batch"]}
    reasons: list[str] = []
    nulls = 0
    cells = 0
    for f in spec.inputs:
        for row in rows:
            cells += 1
            value = row.get(f.name)
            if value is None:
                nulls += 1
                if f.required:
                    reasons.append(f"missing required field {f.name!r}")
                continue
            ok_type = {
                "float": isinstance(value, (int, float))
                         and not isinstance(value, bool),
                "int": isinstance(value, int)
                       and not isinstance(value, bool),
                "str": isinstance(value, str),
                "bool": isinstance(value, bool),
            }[f.type]
            if not ok_type:
                reasons.append(f"field {f.name!r}: expected {f.type}")
                continue
            if isinstance(value, (int, float)):
                if f.min_value is not None and value < f.min_value:
                    reasons.append(f"field {f.name!r}: below min {f.min_value}")
                if f.max_value is not None and value > f.max_value:
                    reasons.append(f"field {f.name!r}: above max {f.max_value}")
    null_rate = nulls / cells if cells else 1.0
    if null_rate > spec.max_null_rate:
        reasons.append(
            f"null rate {null_rate:.3f} > ceiling {spec.max_null_rate}")
    # Dedupe while keeping first-seen order; cap the report length.
    seen: list[str] = []
    for r in reasons:
        if r not in seen:
            seen.append(r)
    return {"passed": not seen, "rows": len(rows),
            "null_rate": round(null_rate, 4), "reasons": seen[:10]}


def readiness_verdict(spec: OnboardingSpec, metrics: dict,
                      sample_rows: list[dict]) -> dict:
    """Production-readiness gate: valid spec + metric floor + clean data."""
    problems = validate_spec(spec)
    auc = metrics.get("auc")
    if auc is None or auc < spec.min_auc:
        problems.append(f"auc {auc} below readiness floor {spec.min_auc}")
    batch = check_batch(spec, sample_rows)
    if not batch["passed"]:
        problems.extend(f"data quality: {r}" for r in batch["reasons"])
    return {"ready": not problems, "model": spec.model_name,
            "version": spec.version, "mode": spec.inference_mode,
            "problems": problems}


def r_to_python_parity(r_scores: list[float], python_scores: list[float],
                       tolerance: float = 1e-6,
                       max_mismatch_rate: float = 0.0) -> dict:
    """Prove a Python port reproduces the R workflow it replaces.

    Compares row-aligned scores exported from the R model against the
    Python implementation: max/mean absolute difference, the share of
    rows outside ``tolerance``, and a cutover verdict. NaN on either
    side counts as a mismatch, never as agreement.
    """
    if len(r_scores) != len(python_scores):
        return {"passed": False, "rows": 0,
                "reasons": [f"row count differs: R={len(r_scores)} "
                            f"Python={len(python_scores)}"]}
    if not r_scores:
        return {"passed": False, "rows": 0, "reasons": ["no rows to compare"]}
    diffs: list[float] = []
    mismatches = 0
    for r_val, py_val in zip(r_scores, python_scores):
        if math.isnan(r_val) or math.isnan(py_val):
            mismatches += 1
            continue
        diff = abs(r_val - py_val)
        diffs.append(diff)
        if diff > tolerance:
            mismatches += 1
    rate = mismatches / len(r_scores)
    reasons = []
    if rate > max_mismatch_rate:
        reasons.append(
            f"mismatch rate {rate:.4f} > allowed {max_mismatch_rate} "
            f"at tolerance {tolerance}")
    return {
        "passed": not reasons,
        "rows": len(r_scores),
        "max_abs_diff": max(diffs) if diffs else None,
        "mean_abs_diff": (sum(diffs) / len(diffs)) if diffs else None,
        "mismatches": mismatches,
        "mismatch_rate": round(rate, 4),
        "reasons": reasons,
    }
