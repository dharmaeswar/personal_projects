"""Tests for aws_platform_ops (Rocket R-083686 update, Dec 15, 2026)."""

import pytest

from data_platform_operations.aws_platform_ops import (
    MetricSample,
    ResourceUsage,
    check_infrastructure_plan,
    error_budget,
    least_privilege_scope,
    redact_for_ai,
    rightsizing_recommendations,
    trend_alert,
)


def samples(values):
    return [MetricSample(minute=i, value=v) for i, v in enumerate(values)]


def test_trend_alert_fires_on_sustained_breach():
    assert trend_alert(samples([10, 95, 97, 99]), threshold=90)["firing"] is True


def test_trend_alert_ignores_single_spike():
    result = trend_alert(samples([10, 20, 99]), threshold=90)
    assert result["firing"] is False
    assert "spike" in result["reason"]


def test_trend_alert_empty_is_unknown_not_healthy():
    result = trend_alert([], threshold=90)
    assert result["firing"] is False
    assert "unknown" in result["reason"]


def test_trend_alert_rejects_bad_consecutive():
    with pytest.raises(ValueError):
        trend_alert(samples([1]), threshold=90, consecutive=0)


def test_error_budget_healthy_at_risk_exhausted():
    assert error_budget(100_000, 10)["status"] == "healthy"
    assert error_budget(100_000, 60)["status"] == "at_risk"
    exhausted = error_budget(100_000, 150)
    assert exhausted["status"] == "exhausted"
    assert exhausted["remaining"] < 0


def test_error_budget_no_events_unknown():
    assert error_budget(0, 0)["status"] == "unknown"


def test_rightsizing_idle_oversized_and_lifecycle():
    resources = [
        ResourceUsage("idle-wh", "warehouse", 2, 5, 800, last_access_days_ago=45),
        ResourceUsage("big-compute", "compute", 12, 20, 1000),
        ResourceUsage("cold-lake", "lake-storage", 50, 50, 200, last_access_days_ago=120),
        ResourceUsage("healthy", "compute", 65, 70, 500),
    ]
    findings = rightsizing_recommendations(resources)
    by_name = {f["resource"]: f for f in findings}
    assert by_name["idle-wh"]["action"] == "stop_or_delete_idle"
    assert by_name["idle-wh"]["est_monthly_saving"] == 800
    assert by_name["big-compute"]["est_monthly_saving"] == 500
    assert by_name["cold-lake"]["action"] == "lifecycle_to_archive_tier"
    assert "healthy" not in by_name
    # Sorted by saving, largest first.
    assert findings[0]["est_monthly_saving"] >= findings[-1]["est_monthly_saving"]


def test_plan_guardrails_block_unsafe_resources():
    plan = [{
        "name": "lake-bucket", "encrypted": False, "public": True,
        "tags": {"team": "data"}, "iam_actions": ["s3:*"],
    }]
    result = check_infrastructure_plan(plan)
    assert result["approved"] is False
    text = " ".join(result["findings"])
    assert "encryption" in text and "public" in text
    assert "cost_center" in text and "wildcard" in text


def test_plan_guardrails_approve_clean_resource():
    plan = [{
        "name": "warehouse", "encrypted": True, "public": False,
        "tags": {"team": "data", "cost_center": "cc1", "environment": "prod"},
        "iam_actions": ["s3:GetObject", "logs:PutLogEvents"],
    }]
    assert check_infrastructure_plan(plan) == {"approved": True, "findings": []}


def test_least_privilege_default_deny_and_prefix():
    result = least_privilege_scope(
        ["s3:GetObject", "s3:DeleteBucket", "*"], ["s3:Get*", "logs:PutLogEvents"]
    )
    assert result["granted"] == ["s3:GetObject"]
    assert result["denied"] == ["s3:DeleteBucket", "*"]


def test_redact_for_ai_removes_secrets_and_pii():
    text = "mail a@b.com key AKIAIOSFODNN7EXAMPLE card 4111 1111 1111 1111 ok"
    result = redact_for_ai(text)
    assert "a@b.com" not in result["text"]
    assert "AKIA" not in result["text"]
    assert "4111" not in result["text"]
    assert set(result["redacted_kinds"]) == {"email", "aws_access_key", "card_number"}


def test_redact_for_ai_clean_text_unchanged():
    result = redact_for_ai("pipeline latency is within SLA")
    assert result["text"] == "pipeline latency is within SLA"
    assert result["redacted_kinds"] == []
