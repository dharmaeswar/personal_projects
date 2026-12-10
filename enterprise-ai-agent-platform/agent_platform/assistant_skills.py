"""Natural-language AI assistant skill framework (added Dec 10, 2026).

Built for the Esri Software Development Engineer I - AI Assistant,
ArcGIS Enterprise role (Req 2026-4848): an AI Assistant framework with
framework-based skills, prompts and agents in Python, natural-language
understanding/generation over LLM and embedding-model interfaces.

Honest scope: all data is synthetic and seeded. No live LLM, embedding
model, LangChain, Semantic Kernel, LangGraph, GIS or ArcGIS system is
called. Embeddings here are deterministic hashed token vectors (a local
stand-in behind the same cosine-similarity interface a real embedding
model plugs into), prompt rendering is explicit string templating, and
agent orchestration is a small typed state graph (nodes + conditional
edges) with the same shape as graph-orchestration tools. Answers are
extractive: every claim cites a retrieved catalog entry, and the
assistant refuses when nothing supports an answer.
"""
from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field

STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "what",
    "how", "why", "when", "where", "who", "on", "in", "of", "to", "for",
    "and", "or", "do", "does", "did", "it", "its", "this", "that", "with",
    "by", "at", "from", "as", "not", "no", "if", "then", "than", "show",
    "me", "find", "list", "give",
}

EMBED_DIM = 1024
MIN_ROUTE_SCORE = 0.08
MIN_ANSWER_SCORE = 0.10


def tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", text.lower())
            if t not in STOPWORDS]


def embed(text: str) -> list[float]:
    """Deterministic hashed embedding stand-in, L2-normalised."""
    vec = [0.0] * EMBED_DIM
    for tok in tokens(text):
        digest = hashlib.sha256(tok.encode()).digest()
        idx = int.from_bytes(digest[:3], "big") % EMBED_DIM
        vec[idx] += 1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


@dataclass(frozen=True)
class Skill:
    """One framework-based assistant skill: prompt + tool + guardrails."""
    name: str
    description: str
    prompt_template: str
    required_slots: tuple[str, ...] = ()

    def render_prompt(self, question: str, context: str) -> str:
        return self.prompt_template.format(question=question, context=context)


@dataclass
class CatalogEntry:
    entry_id: str
    title: str
    text: str


# Seeded synthetic catalog the skills answer from (no real GIS data).
CATALOG = [
    CatalogEntry("CAT-001", "Flood risk layer",
                 "Flood risk zones show areas with high flood probability "
                 "near rivers, updated from elevation and rainfall data."),
    CatalogEntry("CAT-002", "Population density layer",
                 "Population density counts residents per square kilometre "
                 "from census blocks, used for service planning."),
    CatalogEntry("CAT-003", "Road network layer",
                 "Road network lines carry speed limits and road class, "
                 "used for routing and drive-time analysis."),
    CatalogEntry("CAT-004", "Land use layer",
                 "Land use polygons classify parcels as residential, "
                 "commercial, industrial or agricultural."),
    CatalogEntry("CAT-005", "Elevation model",
                 "The elevation model stores ground height per cell and "
                 "supports slope, viewshed and watershed analysis."),
]

SKILLS = [
    Skill(
        "search-catalog",
        "Find data layers and datasets matching a natural-language query",
        "You are a data catalog assistant. Answer only from the context.\n"
        "Context:\n{context}\nQuestion: {question}\n"
        "Cite the entry id for every claim."),
    Skill(
        "explain-layer",
        "Explain what a data layer contains and how it is used",
        "You explain data layers in plain language.\n"
        "Context:\n{context}\nQuestion: {question}\n"
        "Cite the entry id for every claim."),
    Skill(
        "summarize-analysis",
        "Summarize analysis options such as routing, slope or density",
        "You summarize analysis workflows step by step.\n"
        "Context:\n{context}\nQuestion: {question}\n"
        "Cite the entry id for every claim."),
]


@dataclass
class AssistantState:
    question: str
    skill: str | None = None
    route_score: float = 0.0
    prompt: str = ""
    retrieved: list[tuple[CatalogEntry, float]] = field(default_factory=list)
    answer: str = ""
    citations: list[str] = field(default_factory=list)
    refused: bool = False
    trace: list[str] = field(default_factory=list)


class SkillRouter:
    """Routes a question to a skill by embedding cosine similarity."""

    def __init__(self, skills: list[Skill] = SKILLS) -> None:
        self._skills = skills
        self._vectors = [(s, embed(f"{s.name} {s.description}"))
                         for s in skills]

    def route(self, question: str) -> tuple[Skill | None, float]:
        q = embed(question)
        scored = sorted(((cosine(q, v), s) for s, v in self._vectors),
                        key=lambda pair: pair[0], reverse=True)
        best_score, best = scored[0]
        if best_score < MIN_ROUTE_SCORE:
            return None, best_score
        return best, best_score


class AssistantGraph:
    """Typed state graph: route -> retrieve -> prompt -> answer -> validate.

    Conditional edges: an unroutable question or weak retrieval goes
    straight to the refuse node instead of generating an answer.
    """

    def __init__(self, catalog: list[CatalogEntry] = CATALOG,
                 router: SkillRouter | None = None) -> None:
        self._catalog = catalog
        self._vectors = [(e, embed(f"{e.title} {e.text}")) for e in catalog]
        self._router = router or SkillRouter()

    def _retrieve(self, question: str, k: int = 3):
        q = embed(question)
        scored = sorted(((cosine(q, v), e) for e, v in self._vectors),
                        key=lambda pair: pair[0], reverse=True)
        return [(e, s) for s, e in scored[:k] if s >= MIN_ANSWER_SCORE]

    def run(self, question: str) -> AssistantState:
        state = AssistantState(question=question)
        # Node: route
        skill, score = self._router.route(question)
        state.trace.append("route")
        state.route_score = round(score, 4)
        if skill is None:
            return self._refuse(state, "no skill matches this question")
        state.skill = skill.name
        # Node: retrieve (embedding search over the catalog)
        state.trace.append("retrieve")
        state.retrieved = self._retrieve(question)
        if not state.retrieved:
            return self._refuse(state, "no catalog entry supports an answer")
        # Node: prompt (render the skill's prompt template with context)
        state.trace.append("prompt")
        context = "\n".join(f"[{e.entry_id}] {e.title}: {e.text}"
                            for e, _ in state.retrieved)
        state.prompt = skill.render_prompt(question, context)
        # Node: answer (extractive generation stand-in, cited)
        state.trace.append("answer")
        top, _ = state.retrieved[0]
        state.answer = f"{top.text} [{top.entry_id}]"
        state.citations = [top.entry_id]
        # Node: validate (every citation must exist in retrieved set)
        state.trace.append("validate")
        known = {e.entry_id for e, _ in state.retrieved}
        if not set(state.citations) <= known:
            return self._refuse(state, "citation check failed")
        return state

    @staticmethod
    def _refuse(state: AssistantState, reason: str) -> AssistantState:
        state.trace.append("refuse")
        state.refused = True
        state.answer = f"I cannot answer that from the catalog: {reason}."
        state.citations = []
        return state


def run_demo() -> list[AssistantState]:
    graph = AssistantGraph()
    questions = [
        "Find layers about flood risk near rivers",
        "Explain the population density layer",
        "What is the capital of France?",
    ]
    return [graph.run(q) for q in questions]


if __name__ == "__main__":
    for result in run_demo():
        print(result.question)
        print(f"  skill={result.skill} refused={result.refused} "
              f"trace={'->'.join(result.trace)}")
        print(f"  {result.answer}")
