"""AI SDLC agent platform — reusable CI/CD pipeline templates.

A platform team does not hand each service a blank workflow file: it ships
golden-path pipeline templates — lint, test, security scan, build, deploy —
with quality gates wired in, so every service gets the same checks and the
same release discipline. These templates are the reusable-workflow side of
the platform: a team picks a template, the platform renders a GitHub
Actions workflow from it, and the AI-SDLC agents (codegen, review,
testgen, release gate) run as stages inside the pipeline instead of beside
it.

Everything here is deterministic and standard-library only. The rendered
YAML is a starting point a team copies into `.github/workflows/`; it is
not executed by this module.
"""

from __future__ import annotations

from dataclasses import dataclass, field

KNOWN_GATES = {"tests", "lint", "security-scan", "review-approval", "ai-review"}

#: Gates that must pass before any later stage runs. A stage carrying one
#: of these is rendered as a blocking job: later jobs `need` it.
BLOCKING_GATES = {"tests", "lint", "security-scan", "ai-review"}


@dataclass
class Stage:
    """One step of a pipeline template."""

    name: str
    commands: list[str]
    gate: str | None = None
    needs_approval: bool = False
    runs_on: str = "ubuntu-latest"


@dataclass
class PipelineTemplate:
    """A reusable CI/CD pipeline: triggers plus an ordered list of stages."""

    name: str
    description: str
    triggers: list[str] = field(default_factory=lambda: ["push", "pull_request"])
    stages: list[Stage] = field(default_factory=list)


def validate(template: PipelineTemplate) -> list[str]:
    """Return every problem with a template; an empty list means it is valid."""
    errors: list[str] = []
    if not template.name.strip():
        errors.append("template name must not be empty")
    if not template.triggers:
        errors.append("template must declare at least one trigger")
    if not template.stages:
        errors.append("template must declare at least one stage")
    seen: set[str] = set()
    for stage in template.stages:
        if not stage.name.strip():
            errors.append("stage name must not be empty")
            continue
        if stage.name in seen:
            errors.append(f"duplicate stage name: {stage.name}")
        seen.add(stage.name)
        if not stage.commands:
            errors.append(f"stage {stage.name!r} has no commands")
        for command in stage.commands:
            if not command.strip():
                errors.append(f"stage {stage.name!r} has an empty command")
        if stage.gate is not None and stage.gate not in KNOWN_GATES:
            errors.append(f"stage {stage.name!r} uses unknown gate: {stage.gate}")
    return errors


def _job_id(stage: Stage) -> str:
    return stage.name.lower().replace(" ", "_").replace("-", "_")


def render_github_actions(template: PipelineTemplate) -> str:
    """Render a template as a GitHub Actions workflow (YAML text).

    Raises ValueError on an invalid template. Each stage becomes one job;
    jobs run in template order via `needs`, so a failed gate stage blocks
    every stage after it. A stage with `needs_approval` gets an
    `environment:` block, which is where a repo enforces manual approval.
    """
    errors = validate(template)
    if errors:
        raise ValueError("invalid pipeline template: " + "; ".join(errors))
    lines = [
        f"# Generated from pipeline template: {template.name}",
        f"# {template.description}",
        f"name: {template.name}",
        "",
        "on:",
    ]
    for trigger in template.triggers:
        lines.append(f"  {trigger}:")
    lines += ["", "jobs:"]
    previous_job: str | None = None
    for stage in template.stages:
        job = _job_id(stage)
        lines.append(f"  {job}:")
        lines.append(f"    name: {stage.name}")
        lines.append(f"    runs-on: {stage.runs_on}")
        if previous_job is not None:
            lines.append(f"    needs: {previous_job}")
        if stage.needs_approval:
            lines.append("    environment: production")
        if stage.gate is not None:
            lines.append(f"    # quality gate: {stage.gate}")
        lines.append("    steps:")
        lines.append("      - uses: actions/checkout@v4")
        for i, command in enumerate(stage.commands, start=1):
            lines.append(f"      - name: step {i}")
            lines.append(f"        run: {command}")
        previous_job = job
    return "\n".join(lines) + "\n"


def template_summary(template: PipelineTemplate) -> dict:
    """Small roll-up: stage count, gated stages, approval stages."""
    return {
        "name": template.name,
        "stages": len(template.stages),
        "gated_stages": sum(1 for s in template.stages if s.gate is not None),
        "approval_stages": sum(1 for s in template.stages if s.needs_approval),
        "stage_names": [s.name for s in template.stages],
    }


def _python_service() -> PipelineTemplate:
    return PipelineTemplate(
        name="python-service",
        description="Golden-path CI/CD for a Python service: lint, test, scan, build, deploy.",
        stages=[
            Stage("lint", ["python -m ruff check ."], gate="lint"),
            Stage("test", ["python -m pytest -q"], gate="tests"),
            Stage("security scan", ["python -m pip_audit"], gate="security-scan"),
            Stage("build", ["docker build -t service:latest ."]),
            Stage("deploy", ["./deploy.sh"], needs_approval=True),
        ],
    )


def _ai_sdlc() -> PipelineTemplate:
    return PipelineTemplate(
        name="ai-sdlc",
        description="AI-enabled SDLC: agent codegen, AI review gate, agent testgen, release gate.",
        stages=[
            Stage("codegen", ["python run_demo.py --stage codegen"]),
            Stage("ai review", ["python run_demo.py --stage review"], gate="ai-review"),
            Stage("testgen", ["python -m pytest -q"], gate="tests"),
            Stage("release gate", ["python run_demo.py --stage release"], gate="review-approval"),
        ],
    )


def _python_library() -> PipelineTemplate:
    return PipelineTemplate(
        name="python-library",
        description="CI/CD for a Python library: test, build, publish with approval.",
        triggers=["push", "pull_request", "release"],
        stages=[
            Stage("test", ["python -m pytest -q"], gate="tests"),
            Stage("build", ["python -m build"]),
            Stage("publish", ["python -m twine upload dist/*"], needs_approval=True),
        ],
    )


BUILTIN_TEMPLATES: dict[str, PipelineTemplate] = {
    "python-service": _python_service(),
    "ai-sdlc": _ai_sdlc(),
    "python-library": _python_library(),
}


def get_template(name: str) -> PipelineTemplate:
    """Return a built-in template by name; raises KeyError for unknown names."""
    return BUILTIN_TEMPLATES[name]
