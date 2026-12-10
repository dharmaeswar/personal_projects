"""Client implementation / go-live readiness logic (synthetic, local only).

Models the checks an implementation engineer runs before a trading-platform
go-live: environment configuration validation, a staged checklist with
sign-off gates, shell runbook rendering, and a readiness report. No real
hosts, clients, or connectivity protocols are touched; every environment
is a plain data structure supplied by the caller.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

REQUIRED_ENV_VARS = ("JAVA_HOME", "APP_HOME", "LOG_DIR", "CONFIG_DIR")
SUPPORTED_JAVA = (11, 17, 21)
_HOST_RE = re.compile(r"^[a-z0-9][a-z0-9.-]*\.[a-z]{2,}$")


@dataclass
class Environment:
    """One client environment awaiting implementation."""

    client: str
    hostname: str
    java_version: int
    app_port: int
    env_vars: dict
    directories: tuple = ()
    git_branch: str = "main"

    def validate(self) -> list:
        """Return every configuration problem, in a stable order."""
        problems = []
        if not self.client.strip():
            problems.append("client name is empty")
        if not _HOST_RE.match(self.hostname or ""):
            problems.append(f"hostname {self.hostname!r} is not a valid FQDN")
        if self.java_version not in SUPPORTED_JAVA:
            problems.append(
                f"Java {self.java_version} unsupported; use one of {SUPPORTED_JAVA}"
            )
        if not 1024 <= self.app_port <= 65535:
            problems.append(f"app_port {self.app_port} outside 1024-65535")
        for name in REQUIRED_ENV_VARS:
            if not str(self.env_vars.get(name, "")).strip():
                problems.append(f"missing required env var {name}")
        for path in self.directories:
            if not path.startswith("/"):
                problems.append(f"directory {path!r} is not an absolute path")
        if self.git_branch.strip() in ("", "HEAD"):
            problems.append("git_branch must name a real branch")
        return problems

    @property
    def is_valid(self) -> bool:
        return not self.validate()


STAGES = ("provision", "configure", "integrate", "test", "sign_off", "go_live")


@dataclass
class ImplementationChecklist:
    """Staged go-live checklist; stages complete strictly in order."""

    environment: Environment
    completed: list = field(default_factory=list)
    blocked: dict = field(default_factory=dict)

    def complete(self, stage: str) -> None:
        if stage not in STAGES:
            raise ValueError(f"unknown stage {stage!r}")
        expected = self.next_stage
        if stage != expected:
            raise ValueError(f"next stage is {expected!r}, not {stage!r}")
        if stage == "configure" and not self.environment.is_valid:
            raise ValueError(
                "environment invalid: " + "; ".join(self.environment.validate())
            )
        if stage in self.blocked:
            raise ValueError(f"stage {stage!r} is blocked: {self.blocked[stage]}")
        self.completed.append(stage)

    def block(self, stage: str, reason: str) -> None:
        if stage not in STAGES:
            raise ValueError(f"unknown stage {stage!r}")
        if stage in self.completed:
            raise ValueError(f"stage {stage!r} already completed")
        self.blocked[stage] = reason

    def unblock(self, stage: str) -> None:
        self.blocked.pop(stage, None)

    @property
    def next_stage(self):
        for stage in STAGES:
            if stage not in self.completed:
                return stage
        return None

    @property
    def progress_pct(self) -> int:
        return round(100 * len(self.completed) / len(STAGES))

    @property
    def ready_for_go_live(self) -> bool:
        return self.completed == list(STAGES[:-1]) and not self.blocked


def render_runbook(env: Environment) -> str:
    """Render a deterministic Bash runbook for one environment."""
    lines = [
        "#!/usr/bin/env bash",
        "set -euo pipefail",
        f"# Implementation runbook: {env.client} on {env.hostname}",
        f'export JAVA_HOME="{env.env_vars.get("JAVA_HOME", "")}"',
        f'export APP_HOME="{env.env_vars.get("APP_HOME", "")}"',
        f'export LOG_DIR="{env.env_vars.get("LOG_DIR", "")}"',
        f'export CONFIG_DIR="{env.env_vars.get("CONFIG_DIR", "")}"',
        f'java -version  # expect Java {env.java_version}',
        f'git -C "$APP_HOME" checkout {env.git_branch}',
        f'git -C "$APP_HOME" pull --ff-only',
    ]
    for path in env.directories:
        lines.append(f'mkdir -p "{path}"')
    lines += [
        f'ss -tlnp | grep ":{env.app_port} " || echo "port {env.app_port} free"',
        '"$APP_HOME/bin/healthcheck.sh" --port ' + str(env.app_port),
        'echo "implementation checks complete"',
    ]
    return "\n".join(lines) + "\n"


def readiness_report(checklist: ImplementationChecklist) -> dict:
    """Summarise go-live readiness as a JSON-ready dict."""
    env = checklist.environment
    problems = env.validate()
    return {
        "client": env.client,
        "hostname": env.hostname,
        "config_valid": not problems,
        "config_problems": problems,
        "completed_stages": list(checklist.completed),
        "next_stage": checklist.next_stage,
        "blocked": dict(checklist.blocked),
        "progress_pct": checklist.progress_pct,
        "ready_for_go_live": checklist.ready_for_go_live and not problems,
        "verdict": (
            "GO" if checklist.ready_for_go_live and not problems else "NO-GO"
        ),
    }
