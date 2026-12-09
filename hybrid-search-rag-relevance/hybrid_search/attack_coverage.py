"""MITRE ATT&CK coverage mapping for AI-generated emulation scenarios.

Added Dec 9, 2026, for a CrowdStrike — AI Systems Engineer (R31086-1,
SafeMind Platform) application: the role maps attack chains seen by
customers to MITRE ATT&CK TTPs, determines Falcon detection coverage,
and recommends new or improved detection content. This module is the
measurement half of that loop, built on the hybrid-search + RAG stack:
given an attack chain (ordered steps, each naming a tactic and a
technique), it retrieves the supporting knowledge-base passages for
each step, scores how well each tactic is covered by retrieved
evidence, and reports the uncovered TTPs as the prioritized list of
emulation scenarios to generate next.

All data is synthetic and seeded. No real attack chain, customer, or
threat actor is described, and no real detection product is evaluated.
The "knowledge base" is this project's seeded corpus, and the retrieval
side is the local BM25 + TF-IDF hybrid index — the deterministic
stand-in for the production vector search.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .corpus import build_corpus
from .rag import COVERAGE_THRESHOLD, content_terms, coverage_score
from .retrieval import HybridSearch

# MITRE ATT&CK tactics used by the seeded chains, in kill-chain order.
TACTICS = (
    "Reconnaissance",
    "Initial Access",
    "Execution",
    "Persistence",
    "Privilege Escalation",
    "Defense Evasion",
    "Credential Access",
    "Discovery",
    "Lateral Movement",
    "Collection",
    "Exfiltration",
    "Impact",
)


@dataclass(frozen=True)
class AttackStep:
    """One step of an attack chain: a tactic, a technique, and the
    observable behaviour the emulation must reproduce."""

    tactic: str
    technique: str  # e.g. "T1059.001"
    description: str

    def __post_init__(self):
        if self.tactic not in TACTICS:
            raise ValueError(f"unknown tactic {self.tactic!r}")


@dataclass(frozen=True)
class AttackChain:
    chain_id: str
    name: str
    steps: tuple[AttackStep, ...] = ()

    def tactics(self) -> list[str]:
        seen: list[str] = []
        for step in self.steps:
            if step.tactic not in seen:
                seen.append(step.tactic)
        return seen


@dataclass
class StepCoverage:
    step: AttackStep
    # Best retrieved passage for the step (doc id) and its retrieval rank.
    best_doc: str | None
    best_rank: int | None  # 1-based, None when nothing retrieved
    covered: bool  # True when a passage was retrieved in the top-k


@dataclass
class CoverageReport:
    chain_id: str
    steps: list[StepCoverage] = field(default_factory=list)

    @property
    def covered_steps(self) -> int:
        return sum(1 for s in self.steps if s.covered)

    @property
    def total_steps(self) -> int:
        return len(self.steps)

    @property
    def coverage(self) -> float:
        if not self.steps:
            return 0.0
        return self.covered_steps / self.total_steps

    def coverage_by_tactic(self) -> dict[str, float]:
        per_tactic: dict[str, list[bool]] = {}
        for step in self.steps:
            per_tactic.setdefault(step.step.tactic, []).append(step.covered)
        return {t: sum(v) / len(v) for t, v in per_tactic.items()}

    def uncovered_steps(self) -> list[AttackStep]:
        return [s.step for s in self.steps if not s.covered]

    def prioritized_scenarios(self) -> list[str]:
        """Uncovered steps ordered by kill-chain order — the emulation
        scenarios to generate first, earliest tactic first."""
        order = {t: i for i, t in enumerate(TACTICS)}
        uncovered = self.uncovered_steps()
        uncovered.sort(key=lambda s: order[s.tactic])
        return [f"{s.tactic} / {s.technique}: {s.description}" for s in uncovered]


def build_demo_chains() -> list[AttackChain]:
    """Two seeded chains over the vocabulary the corpus actually covers
    (VPN, credentials, Kubernetes deploys) plus one deliberately
    uncovered step each, so coverage is measurable, not 100%."""
    return [
        AttackChain(
            "CHAIN-01", "Stolen VPN credentials to cloud workload",
            steps=(
                AttackStep("Initial Access", "T1078",
                           "sign in with stolen VPN credentials"),
                AttackStep("Credential Access", "T1110.001",
                           "password spraying against the VPN portal"),
                AttackStep("Persistence", "T1078.004",
                           "keep the stolen VPN session alive"),
            ),
        ),
        AttackChain(
            "CHAIN-02", "Container escape via bad deploy",
            steps=(
                AttackStep("Initial Access", "T1190",
                           "exploit a public-facing Kubernetes service"),
                AttackStep("Execution", "T1059.003",
                           "run commands inside the container"),
                AttackStep("Privilege Escalation", "T1611",
                           "escape the container to the host"),
            ),
        ),
    ]


def measure_coverage(chain: AttackChain, top_k: int = 3) -> CoverageReport:
    """Map each chain step to retrieved passages and score coverage.

    A step is covered only when a retrieved passage in the top-k clears
    the same IDF-weighted content-term grounding bar the RAG pipeline
    uses (0.30): the passage must actually discuss the step's distinctive
    terms, not merely share stopwords with it. Retrieval is the same
    BM25 + TF-IDF fusion the RAG pipeline uses, so a step with no
    supporting knowledge in the corpus scores uncovered — the signal
    that a new emulation scenario is needed. The best document is the
    top hybrid-fused hit that clears the bar.
    """
    docs = build_corpus()
    search = HybridSearch(docs)
    report = CoverageReport(chain_id=chain.chain_id)
    for step in chain.steps:
        terms = content_terms(step.description)
        result = search.search(step.description, top_k=top_k)
        best = None
        rank = None
        for i, scored in enumerate(result["hybrid"], start=1):
            if coverage_score(scored.doc, terms, docs) >= COVERAGE_THRESHOLD:
                best = scored.doc
                rank = i
                break
        if best is not None:
            report.steps.append(StepCoverage(
                step=step, best_doc=best.doc_id, best_rank=rank, covered=True))
        else:
            report.steps.append(StepCoverage(
                step=step, best_doc=None, best_rank=None, covered=False))
    return report
