"""AgentCore-style runtime: sessions, step budget, retries, observability.

An agent runs inside a session with a step budget that stops runaway
agents; a failing tool call retries with backoff; every step, tool call,
latency, and token count is recorded in an observability trace that
exports as JSON — the monitoring and observability surface the posting
names.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field


@dataclass
class TraceStep:
    name: str
    kind: str  # plan | retrieve | tool | guardrail | classify
    detail: str
    latency_ms: float
    tokens: int = 0


@dataclass
class AgentSession:
    session_id: str
    agent_name: str
    step_budget: int = 12
    steps_used: int = 0
    trace: list[TraceStep] = field(default_factory=list)

    def record(self, name: str, kind: str, detail: str,
               latency_ms: float, tokens: int = 0) -> None:
        self.trace.append(TraceStep(name, kind, detail, latency_ms, tokens))

    def total_latency_ms(self) -> float:
        return round(sum(s.latency_ms for s in self.trace), 2)

    def total_tokens(self) -> int:
        return sum(s.tokens for s in self.trace)

    def to_dict(self) -> dict:
        return {
            "session_id": self.session_id,
            "agent_name": self.agent_name,
            "steps_used": self.steps_used,
            "total_latency_ms": self.total_latency_ms(),
            "total_tokens": self.total_tokens(),
            "trace": [
                {"name": s.name, "kind": s.kind, "detail": s.detail,
                 "latency_ms": s.latency_ms, "tokens": s.tokens}
                for s in self.trace
            ],
        }


class StepBudgetExceeded(RuntimeError):
    pass


class AgentRuntime:
    """Runs agent steps inside a session, enforcing the step budget."""

    def __init__(self, agent_name: str, step_budget: int = 12) -> None:
        self.agent_name = agent_name
        self.step_budget = step_budget

    def new_session(self) -> AgentSession:
        return AgentSession(session_id=str(uuid.uuid4())[:8],
                            agent_name=self.agent_name,
                            step_budget=self.step_budget)

    def run_step(self, session: AgentSession, name: str, kind: str,
                 fn, tokens: int = 0, retries: int = 2):
        """Run one step, retrying a failing call with backoff."""
        if session.steps_used >= session.step_budget:
            raise StepBudgetExceeded(
                f"step budget {session.step_budget} exceeded at step {name}")
        session.steps_used += 1
        start = time.monotonic()
        last_error: Exception | None = None
        for attempt in range(retries + 1):
            try:
                result = fn()
                latency = round((time.monotonic() - start) * 1000, 2)
                session.record(name, kind, f"ok (attempt {attempt + 1})",
                               latency, tokens)
                return result
            except Exception as exc:  # noqa: BLE001 - retry then re-raise
                last_error = exc
                time.sleep(0.01 * (2 ** attempt))
        latency = round((time.monotonic() - start) * 1000, 2)
        session.record(name, kind, f"failed: {last_error}", latency, tokens)
        raise last_error  # type: ignore[misc]
