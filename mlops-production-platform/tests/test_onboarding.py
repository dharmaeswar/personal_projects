import math

from mlops.onboarding import (
    FieldSpec,
    OnboardingSpec,
    check_batch,
    r_to_python_parity,
    readiness_verdict,
    validate_spec,
)


def _spec(**overrides):
    base = dict(
        model_name="direct-mail-propensity",
        version="1.2.0",
        runtime="python3.12",
        artifact_uri="s3://models/direct-mail-propensity/1.2.0/model.tar.gz",
        inputs=[FieldSpec("age", "int", min_value=18, max_value=110),
                FieldSpec("income", "float", required=False)],
        outputs=[FieldSpec("score", "float", min_value=0.0, max_value=1.0)],
        inference_mode="batch",
        schedule="cron(0 6 ? * MON-FRI *)",
        min_auc=0.75,
        owner="mlops-team",
    )
    base.update(overrides)
    return OnboardingSpec(**base)


def test_valid_batch_spec_passes():
    assert validate_spec(_spec()) == []


def test_batch_spec_without_schedule_fails():
    problems = validate_spec(_spec(schedule=""))
    assert any("schedule" in p for p in problems)


def test_realtime_spec_needs_instance_type():
    problems = validate_spec(_spec(inference_mode="realtime", schedule=""))
    assert any("instance_type" in p for p in problems)
    ok = _spec(inference_mode="realtime", schedule="",
               instance_type="ml.m5.large")
    assert validate_spec(ok) == []


def test_spec_rejects_bad_runtime_and_artifact():
    problems = validate_spec(_spec(runtime="r4.3", artifact_uri="/local/model"))
    assert any("runtime" in p for p in problems)
    assert any("s3://" in p for p in problems)


def test_spec_rejects_duplicate_fields_and_bad_range():
    spec = _spec(inputs=[FieldSpec("age", "int", min_value=110, max_value=18),
                         FieldSpec("age", "int")])
    problems = validate_spec(spec)
    assert any("duplicate" in p for p in problems)
    assert any("min > max" in p for p in problems)


def test_check_batch_clean_rows_pass():
    rows = [{"age": 45, "income": 82000.0}, {"age": 67, "income": 54000.0}]
    verdict = check_batch(_spec(), rows)
    assert verdict["passed"] is True
    assert verdict["null_rate"] == 0.0


def test_check_batch_flags_missing_type_range_and_nulls():
    rows = [{"income": "high"}, {"age": 12, "income": None}]
    verdict = check_batch(_spec(), rows)
    assert verdict["passed"] is False
    text = " ".join(verdict["reasons"])
    assert "missing required field 'age'" in text
    assert "expected float" in text
    assert "below min" in text
    assert "null rate" in text


def test_readiness_gate_combines_spec_metric_and_data():
    rows = [{"age": 45, "income": 82000.0}]
    ready = readiness_verdict(_spec(), {"auc": 0.81}, rows)
    assert ready["ready"] is True
    weak = readiness_verdict(_spec(), {"auc": 0.70}, rows)
    assert weak["ready"] is False
    assert any("auc" in p for p in weak["problems"])


def test_parity_identical_scores_pass():
    scores = [0.12, 0.87, 0.45]
    verdict = r_to_python_parity(scores, list(scores))
    assert verdict["passed"] is True
    assert verdict["max_abs_diff"] == 0.0
    assert verdict["mismatches"] == 0


def test_parity_within_tolerance_passes_beyond_fails():
    r_scores = [0.500000, 0.250000]
    close = r_to_python_parity(r_scores, [0.5000005, 0.2499996],
                               tolerance=1e-6)
    assert close["passed"] is True
    far = r_to_python_parity(r_scores, [0.51, 0.25], tolerance=1e-6)
    assert far["passed"] is False
    assert far["mismatches"] == 1
    assert far["mismatch_rate"] == 0.5


def test_parity_nan_and_length_mismatch_never_pass():
    nan_case = r_to_python_parity([0.5, math.nan], [0.5, math.nan])
    assert nan_case["passed"] is False
    assert nan_case["mismatches"] == 1
    short = r_to_python_parity([0.5], [0.5, 0.6])
    assert short["passed"] is False
    assert "row count" in short["reasons"][0]
