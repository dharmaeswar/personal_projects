"""Forward Deployed Engineering (FDE) kit for the enterprise AI agent platform.

An FDE engineer does not just build one agent: they embed with a product
team, ship a working AI-powered application on the platform, learn what
was hard about it, and turn the repeatable parts into reusable platform
capabilities — APIs, SDKs, templates and reference implementations — so
the next team ships faster. This module is the tooling for that loop:

- ``Engagement`` — the lifecycle of one FDE embed: discover, prototype,
  evaluate, harden, handoff. Stages advance in order only, and a
  handoff report is produced only once the engagement reaches handoff.
- ``ReferenceApp`` — a reference implementation of an AI-powered app
  built on the platform: retrieval-grounded answers over enterprise
  documents, with a citation per claim and a refusal when no evidence
  matches. It is the example a product team copies.
- ``PatternLibrary`` — the patterns harvested from engagements. A
  pattern is promoted to a named platform capability only with an
  explicit decision, so the library never silently grows.
- ``ClientSdk`` — a thin SDK-style client over the platform: one call
  that retrieves context, traces the run and returns a grounded answer,
  so product teams adopt the platform through one stable surface.

Everything is deterministic and offline: retrieval is the platform's
TF-IDF index, answers are composed from retrieved passages only, and
no live model is called.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from .evaluation import EvalResult
from .observability import Dashboard, RunRecord, Tracer
from .retrieval import RetrievalIndex

STAGES = ("discover", "prototype", "evaluate", "harden", "handoff")

PATTERN_KINDS = ("retrieval", "tool", "evaluation", "template", "sdk")

NO_EVIDENCE = "No enterprise evidence found for this question."


@dataclass
class Pattern:
    """One repeatable solution harvested from an FDE engagement."""

    name: str
    kind: str
    description: str
    source_engagement: str
    promoted: bool = False
    promoted_to: str = ""

    def __post_init__(self) -> None:
        if self.kind not in PATTERN_KINDS:
            raise ValueError(f"unknown pattern kind: {self.kind!r}")


class PatternLibrary:
    """Patterns harvested from engagements, promoted only on decision."""

    def __init__(self) -> None:
        self._patterns: dict[str, Pattern] = {}

    def register(self, pattern: Pattern) -> Pattern:
        if pattern.name in self._patterns:
            raise ValueError(f"pattern already registered: {pattern.name!r}")
        self._patterns[pattern.name] = pattern
        return pattern

    def promote(self, name: str, capability: str) -> Pattern:
        """Promote a pattern to a named reusable platform capability."""
        pattern = self._patterns.get(name)
        if pattern is None:
            raise ValueError(f"unknown pattern: {name!r}")
        if pattern.promoted:
            raise ValueError(f"pattern already promoted: {name!r}")
        if not capability.strip():
            raise ValueError("a promoted pattern needs a capability name")
        pattern.promoted = True
        pattern.promoted_to = capability
        return pattern

    def by_kind(self, kind: str) -> list[Pattern]:
        return [p for p in self._patterns.values() if p.kind == kind]

    def promoted_patterns(self) -> list[Pattern]:
        return [p for p in self._patterns.values() if p.promoted]

    def __len__(self) -> int:
        return len(self._patterns)


class Engagement:
    """One FDE embed with a product team, from discovery to handoff."""

    def __init__(self, team: str, problem: str, owner: str) -> None:
        self.team = team
        self.problem = problem
        self.owner = owner
        self._stage = 0
        self._findings: list[str] = []

    @property
    def stage(self) -> str:
        return STAGES[self._stage]

    def advance(self) -> str:
        """Move to the next stage; stages advance in order only."""
        if self._stage >= len(STAGES) - 1:
            raise ValueError("engagement is already at handoff")
        self._stage += 1
        return self.stage

    def record_finding(self, finding: str) -> None:
        if not finding.strip():
            raise ValueError("a finding must not be empty")
        self._findings.append(finding)

    @property
    def findings(self) -> list[str]:
        return list(self._findings)

    def readiness(self, result: EvalResult, max_latency_ms: float = 2000.0,
                  min_pass_rate: float = 0.9) -> dict:
        """Production-readiness verdict from the offline evaluation."""
        reasons: list[str] = []
        if result.pass_rate < min_pass_rate:
            reasons.append(
                f"pass rate {result.pass_rate:.2f} is below {min_pass_rate:.2f}")
        if result.avg_latency_ms > max_latency_ms:
            reasons.append(
                f"avg latency {result.avg_latency_ms:.0f}ms exceeds "
                f"{max_latency_ms:.0f}ms budget")
        if result.failures:
            reasons.append(f"failing cases: {', '.join(result.failures)}")
        return {
            "verdict": "READY" if not reasons else "NOT READY",
            "pass_rate": round(result.pass_rate, 4),
            "avg_latency_ms": round(result.avg_latency_ms, 2),
            "reasons": reasons,
        }

    def handoff_report(self, library: PatternLibrary | None = None) -> dict:
        """The report handed to the product team and the platform team."""
        if self.stage != "handoff":
            raise ValueError(
                f"handoff report needs stage 'handoff', now at {self.stage!r}")
        promoted = library.promoted_patterns() if library else []
        return {
            "team": self.team,
            "problem": self.problem,
            "owner": self.owner,
            "stage": self.stage,
            "findings": list(self._findings),
            "patterns_promoted": [p.promoted_to for p in promoted],
        }


class ReferenceApp:
    """Reference implementation of an AI-powered app on the platform.

    Answers only from retrieved enterprise passages, one citation per
    claim. A question with no matching passage is refused instead of
    answered from nothing — the pattern product teams are meant to copy.
    """

    def __init__(self, name: str, index: RetrievalIndex, top_k: int = 2) -> None:
        self.name = name
        self.index = index
        self.top_k = top_k
        self._asked = 0
        self._grounded = 0

    def ask(self, question: str) -> tuple[str, float]:
        """Answer a question; returns (answer, latency_ms)."""
        started = time.monotonic()
        self._asked += 1
        hits = self.index.retrieve(question, top_k=self.top_k)
        if not hits:
            answer = NO_EVIDENCE
        else:
            self._grounded += 1
            claims = " ".join(
                f"[{hit['doc_id']}] {hit['text']}" for hit in hits)
            answer = f"Based on enterprise evidence: {claims}"
        latency_ms = (time.monotonic() - started) * 1000.0
        return answer, latency_ms

    @property
    def asked(self) -> int:
        return self._asked

    @property
    def grounded_rate(self) -> float:
        if not self._asked:
            return 0.0
        return self._grounded / self._asked


class ClientSdk:
    """Thin SDK-style client over the platform for product teams.

    One call retrieves context, traces the run and returns a grounded
    answer, so teams adopt the platform through a single stable surface
    instead of wiring retrieval, tracing and evaluation themselves.
    """

    def __init__(self, app: ReferenceApp, tracer: Tracer | None = None,
                 dashboard: Dashboard | None = None) -> None:
        self.app = app
        self.tracer = tracer or Tracer()
        self.dashboard = dashboard or Dashboard()
        self._runs = 0

    def ask(self, question: str) -> dict:
        self._runs += 1
        run_id = f"fde-{self._runs}"
        span = self.tracer.start(run_id, "retrieve-and-answer")
        answer, latency_ms = self.app.ask(question)
        grounded = answer != NO_EVIDENCE
        self.tracer.finish(span, status="ok" if grounded else "error",
                           detail="grounded" if grounded else "no evidence")
        self.dashboard.record(RunRecord(
            run_id=run_id, agent_id=self.app.name, latency_ms=latency_ms,
            succeeded=grounded,
            error_category="" if grounded else "no-evidence"))
        return {
            "run_id": run_id,
            "answer": answer,
            "grounded": grounded,
            "latency_ms": round(latency_ms, 2),
        }
