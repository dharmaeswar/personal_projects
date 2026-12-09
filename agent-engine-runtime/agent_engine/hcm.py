"""HCM agentic module — SuccessFactors-style HR workflow agents.

Built for the SAP — Data and Applied Scientist, SuccessFactors HCM role
(744000166034853 / REF6191M): agentic AI systems that automate HR
workflows across the employee lifecycle, grounded in HCM ontologies
(org structures, job taxonomies, lifecycle stages).

What this module adds to the Agent Engine Runtime, in stdlib-only,
deterministic Python:

- A seeded HCM ontology corpus: org structure, job taxonomy, and
  employee-lifecycle documents (onboarding, leave, promotion,
  offboarding, time, benefits, performance, data access). All text is
  synthetic; no real SAP, SuccessFactors, or employee data is used.
- A RAG pipeline over that corpus: sentence-aware chunking, retrieval
  through the runtime's KnowledgeIndex, extractive answers with
  citations, and a grounding-verification gate that refuses when no
  retrieved passage supports an answer.
- Context engineering: prompt templates, a token-budgeted context
  window (system prompt kept, oldest middle dropped first), and
  memory + retrieval injection into the prompt.
- A LangGraph-shaped state graph (plan -> retrieve -> act -> verify ->
  answer) with conditional edges and a loop cap. It mirrors the
  LangGraph StateGraph node/edge shape; LangGraph itself is not a
  dependency and no LLM is called — planning and routing are
  deterministic rules over the seeded ontology.
- Multi-agent roles (onboarding, leave, promotion, offboarding) with
  handoff logic when a question spans lifecycle stages.
- An agent harness: seeded evaluation tasks scored on groundedness,
  tool accuracy, and correct refusal — the test rig / evaluation
  pipeline shape the JD names.

Honest limits: retrieval is token overlap, not embeddings; answers are
extractive sentences from seeded docs, not generated text; the agents
are rule-based policies, not live LLM calls. A real LLM (LangGraph /
LangChain) plugs into the same plan / retrieve / act / verify
interfaces, and its drafts would go through the same grounding gate.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

from .memory import SessionMemory
from .retrieval import Document, KnowledgeIndex, SearchHit

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")

# ---------------------------------------------------------------------------
# Seeded HCM ontology corpus (synthetic; no real HR data)
# ---------------------------------------------------------------------------

# doc_id -> (lifecycle stage, text). Stages mirror the employee lifecycle
# the SuccessFactors HCM JD names: hire, onboard, work, leave, promote,
# review, exit — plus the org/taxonomy ontologies agents reason across.
HCM_CORPUS: Dict[str, Tuple[str, str]] = {
    "org-structure": (
        "org",
        "The org structure has four levels: company, division, department, "
        "and team. Every employee belongs to exactly one team, each team to "
        "one department, and each department to one division. A manager "
        "approves requests for everyone in their reporting line. Matrix "
        "assignments are recorded as secondary teams and never change the "
        "primary reporting line used for approvals.",
    ),
    "job-taxonomy": (
        "org",
        "The job taxonomy has three levels: job family, job function, and "
        "job role. A job family groups related functions, such as "
        "Engineering or People Operations. Each job role carries a grade "
        "band and a set of required skills. A role change to a different "
        "job family requires a new grade-band check before approval.",
    ),
    "onboarding": (
        "onboarding",
        "Onboarding starts on the hire date and runs for 30 days. The new "
        "hire completes identity verification, tax forms, and benefits "
        "enrollment in week one. The hiring manager assigns a buddy and a "
        "30-60-90 plan by day five. IT provisions a laptop and system "
        "access before the first day. The onboarding agent checks each "
        "step off and escalates any step still open after day seven.",
    ),
    "leave-policy": (
        "leave",
        "Employees accrue 1.5 leave days per month worked, up to 18 days "
        "per year. Leave requests need manager approval and must be filed "
        "at least 5 business days before the start date. Sick leave is "
        "separate from annual leave and needs no advance notice. A leave "
        "request that overlaps a team blackout period is routed to the "
        "department head instead of the direct manager.",
    ),
    "promotion": (
        "promotion",
        "A promotion moves an employee to a higher grade band within their "
        "job family or into a new job family. The manager submits a "
        "promotion case with performance evidence and the new grade band. "
        "HR validates the grade-band check and the compensation range "
        "before approval. Promotions take effect on the first day of the "
        "next quarter after approval.",
    ),
    "performance-review": (
        "review",
        "Performance reviews run twice a year, in June and December. Each "
        "review has a self-assessment, a manager assessment, and a "
        "calibration meeting. Ratings are one of four levels: exceeds, "
        "meets, developing, or below expectations. A rating of below "
        "expectations triggers a performance improvement plan within 14 days.",
    ),
    "offboarding": (
        "offboarding",
        "Offboarding starts when a resignation or termination is recorded. "
        "The employee returns equipment, transfers open work, and completes "
        "an exit survey within the last 10 working days. System access is "
        "revoked on the last working day. Final pay includes unused annual "
        "leave up to 10 days. The offboarding agent confirms each step and "
        "escalates any step still open on the last working day.",
    ),
    "time-tracking": (
        "work",
        "Employees log working hours weekly and submit the timesheet by "
        "Friday noon. Overtime above 40 hours per week needs manager "
        "approval before it is logged. Contractors log hours daily and "
        "their timesheets route to the engagement manager, not the team "
        "manager. A missing timesheet blocks the monthly payroll run.",
    ),
    "benefits": (
        "work",
        "Benefits enrollment opens at hire and again each November for the "
        "next plan year. Medical, dental, and vision plans are offered, "
        "plus a retirement plan with a 4 percent employer match. A life "
        "event such as marriage or a new child reopens enrollment for 30 "
        "days. Enrollment changes take effect on the first of the next month.",
    ),
    "data-access": (
        "org",
        "HR data access follows least privilege. Managers see their own "
        "reporting line only. HR partners see their assigned departments. "
        "No agent may expose one employee's pay or performance data to "
        "another employee. Every data access is written to an audit log "
        "with the requester, the record, and the reason.",
    ),
}

# Lifecycle-stage keywords the router uses to pick a specialist role.
_STAGE_KEYWORDS: Dict[str, List[str]] = {
    "onboarding": ["onboard", "new hire", "hire date", "buddy", "first day"],
    "leave": ["leave", "vacation", "sick", "time off", "blackout"],
    "promotion": ["promot", "grade band", "grade-band", "compensation range"],
    "offboarding": ["offboard", "resign", "exit", "last working day", "final pay"],
    "review": ["review", "rating", "calibration", "performance improvement"],
    "work": ["timesheet", "overtime", "benefits", "enrollment", "payroll"],
    "org": ["org structure", "reporting line", "job family", "job taxonomy", "data access"],
}


def _tokens(text: str) -> set:
    return set(_TOKEN_RE.findall(text.lower()))


# Words that carry no topical meaning; excluded from retrieval scoring so
# a chunk cannot win on "and" / "how" / "does" alone.
_STOPWORDS = {
    "a", "an", "the", "and", "or", "of", "to", "in", "on", "for", "by",
    "with", "at", "from", "is", "are", "was", "were", "be", "been", "do",
    "does", "did", "can", "could", "will", "would", "how", "what", "when",
    "where", "who", "whom", "which", "it", "its", "this", "that", "these",
    "those", "i", "you", "he", "she", "we", "they", "my", "your", "his",
    "her", "our", "their", "as", "if", "then", "than", "so", "not", "no",
    "up", "per",
}


def _norm_token(token: str) -> str:
    """Light stemming: strip a trailing 's' so runs/run, days/day match."""
    if len(token) > 3 and token.endswith("s"):
        return token[:-1]
    return token


def _content_tokens(text: str) -> set:
    """Topical tokens only: lowercased, stopwords removed, lightly stemmed."""
    return {_norm_token(t) for t in _TOKEN_RE.findall(text.lower())
            if t not in _STOPWORDS}


def _sentences(text: str) -> List[str]:
    parts = [s.strip() for s in _SENTENCE_RE.split(text.strip())]
    return [s for s in parts if s]


def route_stage(question: str) -> str:
    """Pick the lifecycle stage a question belongs to (deterministic).

    Counts keyword hits per stage; ties break by the fixed stage order
    in _STAGE_KEYWORDS, so routing is stable. Returns "general" when
    nothing matches.
    """
    lowered = question.lower()
    best_stage = "general"
    best_hits = 0
    for stage, keywords in _STAGE_KEYWORDS.items():
        hits = sum(1 for kw in keywords if kw in lowered)
        if hits > best_hits:
            best_hits = hits
            best_stage = stage
    return best_stage


# ---------------------------------------------------------------------------
# RAG pipeline: chunking, retrieval, extractive answer, grounding gate
# ---------------------------------------------------------------------------


def chunk_document(text: str, max_words: int = 40,
                   overlap_words: int = 10) -> List[str]:
    """Split text into sentence-aware chunks of at most max_words words.

    Chunks never split a sentence; consecutive chunks share the last
    overlap_words words so a fact spanning a boundary stays retrievable.
    """
    sentences = _sentences(text)
    chunks: List[str] = []
    current: List[str] = []
    current_words = 0
    for sentence in sentences:
        words = sentence.split()
        if current and current_words + len(words) > max_words:
            chunks.append(" ".join(current))
            keep = " ".join(current).split()[-overlap_words:]
            current = keep + words
            current_words = len(current)
        else:
            current.extend(words)
            current_words += len(words)
    if current:
        chunks.append(" ".join(current))
    return chunks


@dataclass
class RagAnswer:
    question: str
    text: str  # extractive sentences with [doc_id] citations, or a refusal
    cited_doc_ids: List[str] = field(default_factory=list)
    coverage: float = 0.0  # cited-token share of the question's tokens
    refused: bool = False


class HcmRagPipeline:
    """RAG over the seeded HCM corpus: chunk, retrieve, answer, verify."""

    def __init__(self, corpus: Optional[Dict[str, Tuple[str, str]]] = None,
                 max_words: int = 40, overlap_words: int = 10):
        self.corpus = corpus if corpus is not None else HCM_CORPUS
        self.index = KnowledgeIndex()
        self._chunk_doc: Dict[str, str] = {}  # chunk id -> source doc id
        for doc_id, (stage, text) in self.corpus.items():
            for i, chunk in enumerate(
                    chunk_document(text, max_words, overlap_words)):
                chunk_id = f"{doc_id}#c{i}"
                self._chunk_doc[chunk_id] = doc_id
                self.index.add(Document(
                    doc_id=chunk_id, text=chunk, kind="knowledge",
                    metadata={"source_doc": doc_id, "stage": stage}))

    def retrieve(self, query: str, top_k: int = 3) -> List[SearchHit]:
        """Retrieve top chunks, re-ranked on topical (content) tokens.

        The base index ranks on raw token overlap, which lets a chunk win
        on generic words alone. Re-ranking on stopword-filtered, lightly
        stemmed content tokens keeps the ranking topical.
        """
        candidates = self.index.search(query, top_k=10)
        query_tokens = _content_tokens(query)
        if not query_tokens:
            return candidates[:top_k]
        rescored: List[SearchHit] = []
        for hit in candidates:
            doc_tokens = _content_tokens(hit.document.text)
            overlap = len(query_tokens & doc_tokens)
            if overlap == 0:
                continue
            score = overlap / (1.0 + 0.05 * len(hit.document.text.split()))
            rescored.append(SearchHit(document=hit.document, score=score))
        rescored.sort(key=lambda h: (-h.score, h.document.doc_id))
        return rescored[:top_k]

    def answer(self, question: str, top_k: int = 3,
               coverage_gate: float = 0.40) -> RagAnswer:
        """Extractive answer with citations, or a refusal when unsupported.

        Coverage = share of the question's content tokens that appear in
        the retrieved chunks. Below the gate the pipeline refuses instead
        of answering from nothing — the grounding behaviour the JD names.
        """
        hits = self.retrieve(question, top_k=top_k)
        if not hits:
            return RagAnswer(question=question,
                             text="I cannot answer from the HCM knowledge "
                                  "base: no retrieved passage supports it.",
                             coverage=0.0, refused=True)
        retrieved_text = " ".join(h.document.text for h in hits)
        question_tokens = _content_tokens(question)
        covered = question_tokens & _content_tokens(retrieved_text)
        coverage = len(covered) / max(1, len(question_tokens))
        if coverage < coverage_gate:
            return RagAnswer(
                question=question,
                text="I cannot answer from the HCM knowledge base: the "
                     "retrieved passages do not cover the question.",
                coverage=coverage, refused=True)
        cited: List[str] = []
        sentences: List[str] = []
        for hit in hits:
            source = self._chunk_doc[hit.document.doc_id]
            for sentence in _sentences(hit.document.text):
                if _content_tokens(sentence) & question_tokens:
                    sentences.append(f"{sentence} [{source}]")
                    if source not in cited:
                        cited.append(source)
            if len(sentences) >= 2:
                break
        if not sentences:  # pragma: no cover - guarded by coverage check
            return RagAnswer(question=question,
                             text="I cannot answer from the HCM knowledge "
                                  "base: no retrieved passage supports it.",
                             coverage=coverage, refused=True)
        return RagAnswer(question=question, text=" ".join(sentences),
                         cited_doc_ids=cited, coverage=coverage)

    def verify(self, answer: RagAnswer) -> float:
        """Grounding verification: share of cited docs that support the answer.

        A cited doc supports the answer when it shares at least one
        content token with the answer text. Returns 1.0 for a refused
        answer (refusal is the correct grounded behaviour).
        """
        if answer.refused or not answer.cited_doc_ids:
            return 1.0
        answer_tokens = _content_tokens(answer.text)
        supported = 0
        for doc_id in answer.cited_doc_ids:
            if _content_tokens(self.corpus[doc_id][1]) & answer_tokens:
                supported += 1
        return supported / len(answer.cited_doc_ids)

    def chunk_count(self) -> int:
        return len(self.index)


# ---------------------------------------------------------------------------
# Context engineering: prompt templates + token-budgeted context window
# ---------------------------------------------------------------------------


@dataclass
class PromptTemplate:
    """A prompt template: fixed system + role text, slotted question."""

    system: str
    role_instructions: str
    question_slot: str = "{question}"

    def render(self, question: str, memory_block: str = "",
               retrieved_block: str = "") -> str:
        parts = [self.system, self.role_instructions]
        if memory_block:
            parts.append("[memory]\n" + memory_block)
        if retrieved_block:
            parts.append("[retrieved context]\n" + retrieved_block)
        parts.append("Question: " + self.question_slot.format(
            question=question))
        parts.append("Answer only from the retrieved context above. "
                     "If it does not cover the question, say so.")
        return "\n\n".join(parts)


def estimate_tokens(text: str) -> int:
    """Rough token estimate: ~1.3 tokens per word (no model call)."""
    return int(len(text.split()) * 1.3)


class ContextWindow:
    """A token-budgeted context window: system kept, oldest middle dropped.

    Blocks are ordered newest-last. When the budget is exceeded, the
    oldest non-system block is dropped first; the system block is never
    dropped. `kept` reports what survived, so callers can audit it.
    """

    def __init__(self, budget_tokens: int, system: str):
        self.budget_tokens = budget_tokens
        self.system = system
        self.blocks: List[str] = []

    def add(self, block: str) -> None:
        self.blocks.append(block)

    def build(self) -> Tuple[str, List[str]]:
        kept = list(self.blocks)
        while (kept and estimate_tokens(self.system + "\n\n" +
                                        "\n\n".join(kept)) > self.budget_tokens):
            kept.pop(0)
        text = self.system
        if kept:
            text += "\n\n" + "\n\n".join(kept)
        return text, kept

    def token_count(self) -> int:
        text, _ = self.build()
        return estimate_tokens(text)


# ---------------------------------------------------------------------------
# LangGraph-shaped state graph: plan -> retrieve -> act -> verify -> answer
# ---------------------------------------------------------------------------

MAX_LOOPS = 2  # verify-fail -> retrieve again, at most twice, then refuse


@dataclass
class GraphState:
    question: str
    stage: str = "general"
    role: str = "general"
    plan: List[str] = field(default_factory=list)
    retrieved: List[SearchHit] = field(default_factory=list)
    tool_calls: List[Dict[str, str]] = field(default_factory=list)
    answer: Optional[RagAnswer] = None
    grounding: float = 0.0
    loops: int = 0
    trace: List[str] = field(default_factory=list)
    handed_off_to: Optional[str] = None


class HcmStateGraph:
    """Deterministic state graph over the HCM RAG pipeline.

    Nodes mirror a LangGraph StateGraph: plan, retrieve, act (tool use),
    verify (grounding gate), answer. Conditional edges: a failed
    verification loops back to retrieve (up to MAX_LOOPS), then the graph
    refuses; a stage change hands the state to the matching specialist
    role. Every transition is recorded in the trace.
    """

    def __init__(self, pipeline: Optional[HcmRagPipeline] = None):
        self.pipeline = pipeline or HcmRagPipeline()

    def run(self, question: str,
            memory: Optional[SessionMemory] = None) -> GraphState:
        state = GraphState(question=question)
        state.stage = route_stage(question)
        state.role = state.stage
        state.plan = ["route", "retrieve", "act", "verify", "answer"]
        state.trace.append(f"plan: stage={state.stage} role={state.role}")

        if memory is not None:
            state.trace.append(
                "memory: " + memory.context_block(question).split("\n")[0])

        while True:
            state.trace.append("retrieve")
            state.retrieved = self.pipeline.retrieve(question, top_k=3)
            state.tool_calls.append({
                "tool": "search_hcm_knowledge_base",
                "args": question,
                "result": f"{len(state.retrieved)} hits",
            })
            state.trace.append("act: search_hcm_knowledge_base")

            answer = self.pipeline.answer(question, top_k=3)
            state.answer = answer
            state.grounding = self.pipeline.verify(answer)
            state.trace.append(
                f"verify: grounding={state.grounding:.2f} "
                f"refused={answer.refused}")

            if answer.refused:
                state.trace.append("answer: refused (grounding gate)")
                return state
            if state.grounding >= 1.0:
                state.trace.append("answer: grounded")
                return state
            state.loops += 1
            if state.loops > MAX_LOOPS:
                state.answer = RagAnswer(
                    question=question,
                    text="I cannot answer from the HCM knowledge base: "
                         "grounding verification failed.",
                    coverage=answer.coverage, refused=True)
                state.grounding = 1.0
                state.trace.append("answer: refused (loop cap reached)")
                return state
            state.trace.append(f"verify failed: re-retrieve (loop "
                               f"{state.loops})")

    def handoff(self, state: GraphState, new_question: str) -> GraphState:
        """Hand a running state to the specialist role a new question needs.

        The trace keeps the old role, the new role, and the handoff point,
        so a multi-stage employee-lifecycle conversation stays auditable.
        """
        new_stage = route_stage(new_question)
        state.handed_off_to = new_stage
        state.trace.append(
            f"handoff: {state.role} -> {new_stage} "
            f"(question: {new_question[:60]})")
        state.role = new_stage
        state.stage = new_stage
        return state


# ---------------------------------------------------------------------------
# Agent harness: seeded evaluation tasks, groundedness + tool accuracy
# ---------------------------------------------------------------------------

@dataclass
class EvalTask:
    question: str
    expected_doc_ids: List[str]
    expect_refusal: bool = False


SEEDED_EVAL_TASKS: List[EvalTask] = [
    EvalTask("How many leave days do employees accrue per year?",
             ["leave-policy"]),
    EvalTask("When does onboarding start and how long does it run?",
             ["onboarding"]),
    EvalTask("What happens to system access on the last working day?",
             ["offboarding"]),
    EvalTask("What are the four performance review ratings?",
             ["performance-review"]),
    EvalTask("Who approves a leave request during a blackout period?",
             ["leave-policy"]),
    EvalTask("What is the employer match on the retirement plan?",
             ["benefits"]),
    EvalTask("What stock price will SAP reach next quarter?",
             [], expect_refusal=True),
    EvalTask("How do I reset my personal email password?",
             [], expect_refusal=True),
]


@dataclass
class EvalReport:
    tasks: int
    grounded: int  # answers whose citations match the expected docs
    correct_refusals: int
    wrong_refusals: int
    mean_grounding: float
    tool_calls: int
    details: List[Dict[str, object]] = field(default_factory=list)


class HcmHarness:
    """Test rig + evaluation pipeline for the HCM agent graph."""

    def __init__(self, graph: Optional[HcmStateGraph] = None):
        self.graph = graph or HcmStateGraph()

    def evaluate(self, tasks: Optional[List[EvalTask]] = None) -> EvalReport:
        tasks = tasks if tasks is not None else SEEDED_EVAL_TASKS
        grounded = 0
        correct_refusals = 0
        wrong_refusals = 0
        grounding_sum = 0.0
        tool_calls = 0
        details: List[Dict[str, object]] = []
        for task in tasks:
            state = self.graph.run(task.question)
            tool_calls += len(state.tool_calls)
            grounding_sum += state.grounding
            answer = state.answer
            assert answer is not None  # run() always sets an answer
            if task.expect_refusal:
                ok = answer.refused
                correct_refusals += 1 if ok else 0
            else:
                if answer.refused:
                    wrong_refusals += 1
                    ok = False
                else:
                    ok = bool(set(answer.cited_doc_ids)
                              & set(task.expected_doc_ids))
                    grounded += 1 if ok else 0
            details.append({
                "question": task.question,
                "refused": answer.refused,
                "cited": list(answer.cited_doc_ids),
                "expected": list(task.expected_doc_ids),
                "grounding": round(state.grounding, 2),
                "ok": ok,
            })
        return EvalReport(
            tasks=len(tasks), grounded=grounded,
            correct_refusals=correct_refusals,
            wrong_refusals=wrong_refusals,
            mean_grounding=(grounding_sum / len(tasks)) if tasks else 0.0,
            tool_calls=tool_calls, details=details)


def demo_hcm_agent(question: str) -> GraphState:
    """Run one question through the HCM agent graph and return the state."""
    return HcmStateGraph().run(question)
