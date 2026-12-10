"""Tests for the reusable CI/CD pipeline templates."""

import pytest

from sdlc_agents.pipeline_templates import (
    BUILTIN_TEMPLATES,
    PipelineTemplate,
    Stage,
    get_template,
    render_github_actions,
    template_summary,
    validate,
)


def test_builtin_templates_are_all_valid():
    for name, template in BUILTIN_TEMPLATES.items():
        assert validate(template) == [], name


def test_get_template_unknown_name_raises():
    with pytest.raises(KeyError):
        get_template("does-not-exist")


def test_ai_sdlc_template_stage_order():
    template = get_template("ai-sdlc")
    assert template_summary(template)["stage_names"] == [
        "codegen", "ai review", "testgen", "release gate",
    ]


def test_python_service_has_security_scan_gate():
    summary = template_summary(get_template("python-service"))
    assert summary["stages"] == 5
    assert summary["gated_stages"] == 3
    assert summary["approval_stages"] == 1


def test_validate_rejects_duplicate_stage_names():
    template = PipelineTemplate(
        name="dup",
        description="d",
        stages=[Stage("test", ["pytest"]), Stage("test", ["pytest"])],
    )
    assert any("duplicate stage name" in e for e in validate(template))


def test_validate_rejects_stage_without_commands():
    template = PipelineTemplate(
        name="empty",
        description="d",
        stages=[Stage("test", [])],
    )
    assert any("has no commands" in e for e in validate(template))


def test_validate_rejects_unknown_gate():
    template = PipelineTemplate(
        name="bad-gate",
        description="d",
        stages=[Stage("test", ["pytest"], gate="mystery-gate")],
    )
    assert any("unknown gate" in e for e in validate(template))


def test_validate_rejects_template_without_stages():
    template = PipelineTemplate(name="none", description="d", stages=[])
    assert any("at least one stage" in e for e in validate(template))


def test_render_contains_every_stage_in_order():
    rendered = render_github_actions(get_template("ai-sdlc"))
    positions = [rendered.index(f"    name: {name}") for name in
                 ["codegen", "ai review", "testgen", "release gate"]]
    assert positions == sorted(positions)


def test_render_chains_jobs_with_needs():
    rendered = render_github_actions(get_template("python-service"))
    assert "needs: lint" in rendered
    assert "needs: test" in rendered
    assert "needs: security_scan" in rendered


def test_render_contains_stage_commands():
    rendered = render_github_actions(get_template("python-service"))
    assert "python -m pytest -q" in rendered
    assert "docker build -t service:latest ." in rendered


def test_render_marks_approval_stage_with_environment():
    rendered = render_github_actions(get_template("python-library"))
    assert "environment: production" in rendered


def test_render_rejects_invalid_template():
    template = PipelineTemplate(
        name="bad", description="d", stages=[Stage("test", [], gate="nope")],
    )
    with pytest.raises(ValueError, match="invalid pipeline template"):
        render_github_actions(template)
