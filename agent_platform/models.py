"""Core domain models for the enterprise AI agent platform.

An agent is a versioned, deployable unit: a system prompt, a set of tools it
may call, a memory policy and an owner. A workflow is a durable sequence of
steps (each step calls a tool or an agent); a run is one execution of an
agent or a workflow, with per-step results persisted so a failed run can
resume from its last checkpoint instead of starting over.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Tool:
    """A callable capability an agent may use, with required auth scopes."""

    name: str
    description: str
    required_scopes: list[str] = field(default_factory=list)
    parameters: list[str] = field(default_factory=list)


@dataclass
class AgentVersion:
    version: int
    system_prompt: str
    tool_names: list[str]
    model: str = "deterministic-demo"
    max_steps: int = 10


@dataclass
class Agent:
    agent_id: str
    name: str
    owner: str
    tenant: str
    status: str = "draft"  # draft | testing | deployed | retired
    versions: list[AgentVersion] = field(default_factory=list)

    @property
    def current_version(self) -> AgentVersion | None:
        return self.versions[-1] if self.versions else None


@dataclass
class WorkflowStep:
    name: str
    kind: str  # "tool" | "agent"
    target: str  # tool name or agent id
    max_retries: int = 2
    # Name of a compensating tool to run if a later step fails.
    compensate_with: str | None = None


@dataclass
class Workflow:
    workflow_id: str
    name: str
    owner: str
    tenant: str
    steps: list[WorkflowStep] = field(default_factory=list)
    status: str = "draft"  # draft | active | retired


@dataclass
class StepResult:
    step_name: str
    status: str  # succeeded | failed | skipped | compensated
    output: str = ""
    attempts: int = 1


@dataclass
class Run:
    run_id: str
    kind: str  # "agent" | "workflow"
    target_id: str
    tenant: str
    status: str = "running"  # running | succeeded | failed | resumed
    steps: list[StepResult] = field(default_factory=list)
    answer: str = ""
