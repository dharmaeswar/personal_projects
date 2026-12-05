"""Offline and online evaluation for agents on the platform.

Target ThinkTank needs evaluation as a platform capability: offline test
suites that score an agent version before it ships, quality metrics per
category, and online evaluation that samples production runs and flags
drift against the offline baseline. Everything here is deterministic and
offline: the scorer is a caller-supplied function, so the same suite runs
identically in CI and in a demo.
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass, field


@dataclass
class EvalCase:
    """One scored test case: a prompt plus the substrings a good answer must contain."""

    name: str
    prompt: str
    expected: list[str] = field(default_factory=list)
    category: str = "general"
    weight: float = 1.0


@dataclass
class EvalResult:
    agent_id: str
    version: int
    passed: int
    failed: int
    pass_rate: float
    avg_latency_ms: float
    by_category: dict
    failures: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "agent_id": self.agent_id,
            "version": self.version,
            "passed": self.passed,
            "failed": self.failed,
            "pass_rate": round(self.pass_rate, 4),
            "avg_latency_ms": round(self.avg_latency_ms, 2),
            "by_category": self.by_category,
            "failures": self.failures,
        }


def score_answer(answer: str, expected: list[str]) -> bool:
    """Pass only when every expected substring appears in the answer."""
    lowered = answer.lower()
    return all(fragment.lower() in lowered for fragment in expected)


class OfflineSuite:
    """A versioned offline test suite for one agent."""

    def __init__(self, agent_id: str, version: int, cases: list[EvalCase]) -> None:
        if not cases:
            raise ValueError("an evaluation suite needs at least one case")
        self.agent_id = agent_id
        self.version = version
        self.cases = list(cases)

    def run(self, agent_fn) -> EvalResult:
        """agent_fn(prompt) -> (answer, latency_ms). Scores every case."""
        passed = failed = 0
        latencies: list[float] = []
        by_category: dict[str, dict] = {}
        failures: list[str] = []
        for case in self.cases:
            answer, latency_ms = agent_fn(case.prompt)
            latencies.append(float(latency_ms))
            ok = score_answer(answer, case.expected)
            bucket = by_category.setdefault(
                case.category, {"passed": 0, "failed": 0})
            if ok:
                passed += 1
                bucket["passed"] += 1
            else:
                failed += 1
                bucket["failed"] += 1
                failures.append(case.name)
        total = passed + failed
        return EvalResult(
            agent_id=self.agent_id,
            version=self.version,
            passed=passed,
            failed=failed,
            pass_rate=passed / total if total else 0.0,
            avg_latency_ms=statistics.fmean(latencies) if latencies else 0.0,
            by_category=by_category,
            failures=failures,
        )


class OnlineEval:
    """Samples production runs and watches the pass rate against a baseline.

    A run is sampled when ``sample_every`` divides its sequence number, so
    sampling is deterministic. Drift is flagged when the sampled pass rate
    falls more than ``dip_threshold`` below the offline baseline.
    """

    def __init__(self, baseline_pass_rate: float, sample_every: int = 5,
                 dip_threshold: float = 0.05) -> None:
        if not 0.0 <= baseline_pass_rate <= 1.0:
            raise ValueError("baseline pass rate must be between 0 and 1")
        if sample_every < 1:
            raise ValueError("sample_every must be at least 1")
        self.baseline = baseline_pass_rate
        self.sample_every = sample_every
        self.dip_threshold = dip_threshold
        self._sampled: list[bool] = []
        self._seen = 0

    def observe(self, run_passed: bool) -> bool:
        """Record a production run; return True when it is sampled for scoring."""
        self._seen += 1
        if self._seen % self.sample_every != 0:
            return False
        self._sampled.append(bool(run_passed))
        return True

    @property
    def sampled(self) -> int:
        return len(self._sampled)

    def sampled_pass_rate(self) -> float:
        if not self._sampled:
            return 0.0
        return sum(self._sampled) / len(self._sampled)

    def drifted(self) -> bool:
        """True when sampled production quality is below the offline baseline."""
        if not self._sampled:
            return False
        return self.sampled_pass_rate() < self.baseline - self.dip_threshold
