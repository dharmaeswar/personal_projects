"""Tests for the reusable GitHub Actions pipeline templates."""

import pytest

from platform_copilot.github_actions import (
    ENVIRONMENTS,
    REQUIRED_STAGES,
    get_template,
    list_templates,
    promotion_path,
    render_pipeline_template,
    validate_pipeline,
)


def test_templates_cover_every_required_stage():
    for name in list_templates():
        template = get_template(name)
        assert validate_pipeline(template["stages"]) == []


def test_validate_pipeline_reports_missing_stages_in_order():
    assert validate_pipeline(["build", "test"]) == [
        "secret-scan",
        "container-scan",
        "sbom",
        "deploy",
    ]


def test_validate_pipeline_accepts_all_required_stages():
    assert validate_pipeline(REQUIRED_STAGES) == []


def test_rendered_template_contains_every_stage_and_service():
    yaml = render_pipeline_template("python-service", "billing-api", "test")
    for stage in REQUIRED_STAGES:
        assert f"- name: {stage}" in yaml
    assert "SERVICE: billing-api" in yaml
    assert "TARGET_ENV: test" in yaml
    assert "environment: prod" not in yaml


def test_prod_render_pins_manual_approval_environment():
    yaml = render_pipeline_template("container-service", "billing-api", "prod")
    assert "environment: prod" in yaml


def test_unknown_template_and_environment_raise():
    with pytest.raises(ValueError):
        render_pipeline_template("no-such-template", "billing-api")
    with pytest.raises(ValueError):
        render_pipeline_template("python-service", "billing-api", "qa")


def test_promotion_path_steps_through_environments():
    assert promotion_path("dev") == ["test", "staging", "prod"]
    assert promotion_path("staging") == ["prod"]
    assert promotion_path("prod") == []
    assert ENVIRONMENTS[0] == "dev"


def test_unknown_template_lookup_returns_none():
    assert get_template("no-such-template") is None
