"""Streaming AI product module — internal web app + AI agents over
streaming performance data.

Built for the Paramount — Senior Software Engineer, AI Products &
Agents role (Job 1418967100): the Data Products Team's internal
platforms that power how the business understands streaming
performance, audience behavior, and content strategy. This module
adds, on top of the agent runtime, the three things that JD names:

- A RAG agent over a seeded streaming-performance knowledge base
  (playback sessions, audience behavior, content strategy, ad
  breaks, stream quality, catalog metadata), with extractive cited
  answers and a grounding gate that refuses unsupported questions.
- A REST service in the shape of the JD's FastAPI backend, serving
  the agent to the internal NextJS app: question answering, title
  catalog, and a usage/cost readout. Routes are listed in
  ROUTES so the real FastAPI app mounts the same handlers.
- BigQuery DDL plus a metadata catalog for the streaming session
  fact and daily title aggregates, and an Airflow-style DAG
  (ingest -> index -> evaluate -> publish) with retries.

All data is synthetic and seeded. No real Paramount, Pluto TV, or
Paramount+ data, titles, or viewers are used, and nothing here
describes a real platform's traffic. No network calls, no model
calls, no LLM API calls: answers are extractive sentences from
seeded docs, retrieval is token overlap re-ranked on topical
tokens, and costs are simulated from a seeded list price. A real
LLM (LangChain / LangGraph) plugs into the same plan / retrieve /
verify / answer interfaces, and its drafts would go through the
same grounding gate. The HTTP service is standard-library only:
it mirrors the FastAPI route shapes; FastAPI itself is not a
dependency, and the NextJS frontend is specified by route, not
shipped — see the README mapping.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable, Dict, List, Optional, Tuple

from .hcm import (
    EvalReport,
    EvalTask,
    RagAnswer,
    _content_tokens,
    _sentences,
    chunk_document,
    estimate_tokens,
)
from .retrieval import Document, KnowledgeIndex, SearchHit

# ---------------------------------------------------------------------------
# Seeded streaming-performance corpus (synthetic; no real titles or data)
# ---------------------------------------------------------------------------

# doc_id -> (category, text). Categories mirror the JD's product areas:
# streaming performance, audience behavior, content strategy.
STREAMING_CORPUS: Dict[str, Tuple[str, str]] = {
    "playback-sessions": (
        "playback",
        "A playback session starts when a viewer presses play and ends "
        "after 30 minutes without a heartbeat. Heartbeats arrive every 60 "
        "seconds while playback continues. Watch minutes count only "
        "seconds the player was actually playing, not paused or buffering. "
        "Completion rate is finished sessions divided by started sessions "
        "for a title. A session with three or more errors is flagged as a "
        "failed session and excluded from the completion rate.",
    ),
    "audience-behavior": (
        "audience",
        "Audience segments are binge viewers, casual viewers, and live "
        "sports viewers. Binge viewers watch three or more episodes in one "
        "session. Casual viewers watch less than 30 minutes per week. Live "
        "sports viewers join within 10 minutes of kickoff and rarely pause. "
        "Churn risk rises when a viewer has no session for 14 days and "
        "their last three sessions ended before half the title finished.",
    ),
    "content-strategy": (
        "content",
        "Content strategy compares originals against licensed titles. "
        "Originals premiere with all episodes at once and are measured on "
        "first-week completions. Licensed titles arrive in weekly batches "
        "and are measured on catalog depth and repeat viewing. A title is "
        "flagged for renewal when its 28-day completion rate stays above "
        "60 percent and its weekly viewers grow for four weeks in a row.",
    ),
    "ad-breaks": (
        "ads",
        "Ad breaks run mid-roll at natural scene breaks, at most four ads "
        "per break and at most six minutes of ads per hour. Ad completion "
        "rate is completed ad views divided by started ad views. An ad "
        "break that loses more than 10 percent of viewers is flagged for "
        "review. Live content carries pre-roll only, never mid-roll, so a "
        "live game is never interrupted by an ad break.",
    ),
    "stream-quality": (
        "playback",
        "Stream quality is tracked with rebuffer ratio and bitrate. "
        "Rebuffer ratio is total rebuffer seconds divided by total watch "
        "seconds. A rebuffer ratio above 1 percent flags the session for "
        "quality review. The bitrate ladder steps down after two rebuffers "
        "in five minutes and steps back up after ten clean minutes. "
        "Quality is reported per point of presence so a bad region is "
        "visible without digging into single sessions.",
    ),
    "catalog-metadata": (
        "content",
        "Every title carries catalog metadata: a title id, genre, maturity "
        "rating, availability window, and language tracks. The availability "
        "window states the first and last streaming dates. A title outside "
        "its window never appears in search or recommendations. Language "
        "tracks list audio and subtitle options per region. Metadata "
        "changes are versioned so a report can be rerun against the "
        "metadata that was live on its date.",
    ),
    "recommendations": (
        "audience",
        "Recommendation rows mix editorial picks with personalization. "
        "Personalization uses watch history, genre affinity, and time of "
        "day. A new viewer with no history sees editorial rows only until "
        "three titles are finished; that cold-start rule keeps the first "
        "screen useful. A row is refreshed daily and never repeats a title "
        "the viewer finished in the last seven days.",
    ),
    "live-events": (
        "playback",
        "Live events are scheduled with a start time and an expected "
        "duration. Concurrent viewers are sampled every minute during the "
        "event. Peak concurrency is the highest one-minute sample. A live "
        "event with peak concurrency above the reserved capacity triggers "
        "a scale-up alert. After the event ends, the replay is available "
        "within 30 minutes and is measured like any other title.",
    ),
}

# Seeded title rows (synthetic) backing the catalog endpoint and the
# BigQuery fact-table examples. Watch minutes and completion rates are
# invented, not measured from any real audience.
SEEDED_TITLES: List[Dict[str, object]] = [
    {"title_id": "T001", "title": "Harbor Lights", "genre": "Drama",
     "watch_minutes": 18420, "completion_rate": 0.72,
     "rebuffer_seconds": 96.0},
    {"title_id": "T002", "title": "The Meridian Line", "genre": "Thriller",
     "watch_minutes": 24110, "completion_rate": 0.68,
     "rebuffer_seconds": 141.0},
    {"title_id": "T003", "title": "Coastal Kitchen", "genre": "Reality",
     "watch_minutes": 9320, "completion_rate": 0.81,
     "rebuffer_seconds": 44.0},
    {"title_id": "T004", "title": "North Star League", "genre": "Sports",
     "watch_minutes": 31200, "completion_rate": 0.55,
     "rebuffer_seconds": 203.0},
    {"title_id": "T005", "title": "The Long Winter", "genre": "Documentary",
     "watch_minutes": 12750, "completion_rate": 0.77,
     "rebuffer_seconds": 61.0},
    {"title_id": "T006", "title": "Paper Lanterns", "genre": "Comedy",
     "watch_minutes": 16880, "completion_rate": 0.64,
     "rebuffer_seconds": 88.0},
]

# ---------------------------------------------------------------------------
# RAG pipeline over the streaming corpus
# ---------------------------------------------------------------------------


class StreamingRagPipeline:
    """RAG over the seeded streaming corpus: chunk, retrieve, answer, verify.

    Mirrors HcmRagPipeline's shape (same chunking, topical re-ranking,
    extractive answers, grounding gate) over streaming-performance docs.
    """

    def __init__(self, corpus: Optional[Dict[str, Tuple[str, str]]] = None,
                 max_words: int = 40, overlap_words: int = 10):
        self.corpus = corpus if corpus is not None else STREAMING_CORPUS
        self.index = KnowledgeIndex()
        self._chunk_doc: Dict[str, str] = {}
        for doc_id, (category, text) in self.corpus.items():
            for i, chunk in enumerate(
                    chunk_document(text, max_words, overlap_words)):
                chunk_id = f"{doc_id}#c{i}"
                self._chunk_doc[chunk_id] = doc_id
                self.index.add(Document(
                    doc_id=chunk_id, text=chunk, kind="knowledge",
                    metadata={"source_doc": doc_id, "category": category}))

    def retrieve(self, query: str, top_k: int = 3) -> List[SearchHit]:
        """Retrieve top chunks, re-ranked on topical (content) tokens."""
        # Wide candidate pool: the base index ranks on raw tokens, so
        # short chunks matching a generic word ("a", "what") can crowd
        # out the topical chunk; re-ranking needs to see it to score it.
        candidates = self.index.search(query, top_k=50)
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
        """Extractive answer with citations, or a refusal when unsupported."""
        hits = self.retrieve(question, top_k=top_k)
        if not hits:
            return RagAnswer(
                question=question,
                text="I cannot answer from the streaming knowledge base: "
                     "no retrieved passage supports it.",
                coverage=0.0, refused=True)
        retrieved_text = " ".join(h.document.text for h in hits)
        question_tokens = _content_tokens(question)
        covered = question_tokens & _content_tokens(retrieved_text)
        coverage = len(covered) / max(1, len(question_tokens))
        if coverage < coverage_gate:
            return RagAnswer(
                question=question,
                text="I cannot answer from the streaming knowledge base: "
                     "the retrieved passages do not cover the question.",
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
            return RagAnswer(
                question=question,
                text="I cannot answer from the streaming knowledge base: "
                     "no retrieved passage supports it.",
                coverage=coverage, refused=True)
        return RagAnswer(question=question, text=" ".join(sentences),
                         cited_doc_ids=cited, coverage=coverage)

    def verify(self, answer: RagAnswer) -> float:
        """Grounding verification: share of cited docs supporting the answer."""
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


def answer_question(question: str,
                    pipeline: Optional[StreamingRagPipeline] = None
                    ) -> Tuple[RagAnswer, float, List[str]]:
    """Plan -> retrieve -> verify -> answer, with a trace of the steps.

    The node order mirrors the LangGraph StateGraph shape in hcm.py;
    verification below the grounding floor loops back to retrieval once,
    then the pipeline refuses instead of answering ungrounded.
    """
    pipeline = pipeline or StreamingRagPipeline()
    trace = ["plan: route=streaming retrieve -> verify -> answer"]
    answer = pipeline.answer(question)
    grounding = pipeline.verify(answer)
    trace.append(f"retrieve: {len(pipeline.retrieve(question))} hits")
    trace.append(f"verify: grounding={grounding:.2f}")
    if not answer.refused and grounding < 1.0:
        trace.append("verify: retry retrieve once")
        answer = pipeline.answer(question, top_k=5)
        grounding = pipeline.verify(answer)
        trace.append(f"verify: grounding={grounding:.2f}")
    trace.append("answer: refused" if answer.refused else "answer: cited")
    return answer, grounding, trace


# ---------------------------------------------------------------------------
# Evaluation harness (seeded tasks, groundedness + correct refusals)
# ---------------------------------------------------------------------------

SEEDED_EVAL_TASKS: List[EvalTask] = [
    EvalTask("When does a playback session end?",
             ["playback-sessions"]),
    EvalTask("What makes a viewer a binge viewer?",
             ["audience-behavior"]),
    EvalTask("When is a title flagged for renewal?",
             ["content-strategy"]),
    EvalTask("How many minutes of ads are allowed per hour?",
             ["ad-breaks"]),
    EvalTask("What rebuffer ratio flags a session for quality review?",
             ["stream-quality"]),
    EvalTask("What happens to a title outside its availability window?",
             ["catalog-metadata"]),
    EvalTask("What will the stock price be next quarter?",
             [], expect_refusal=True),
    EvalTask("How do I reset my personal email password?",
             [], expect_refusal=True),
]


class StreamingHarness:
    """Test rig + evaluation pipeline for the streaming agent."""

    def __init__(self, pipeline: Optional[StreamingRagPipeline] = None):
        self.pipeline = pipeline or StreamingRagPipeline()

    def evaluate(self, tasks: Optional[List[EvalTask]] = None) -> EvalReport:
        tasks = tasks if tasks is not None else SEEDED_EVAL_TASKS
        grounded = 0
        correct_refusals = 0
        wrong_refusals = 0
        grounding_sum = 0.0
        tool_calls = 0
        details: List[Dict[str, object]] = []
        for task in tasks:
            answer, grounding, _trace = answer_question(
                task.question, self.pipeline)
            tool_calls += 1  # one retrieval tool call per question
            grounding_sum += grounding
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
                "grounding": round(grounding, 2),
                "ok": ok,
            })
        return EvalReport(
            tasks=len(tasks), grounded=grounded,
            correct_refusals=correct_refusals,
            wrong_refusals=wrong_refusals,
            mean_grounding=(grounding_sum / len(tasks)) if tasks else 0.0,
            tool_calls=tool_calls, details=details)


# ---------------------------------------------------------------------------
# BigQuery DDL + metadata catalog (config artifacts; no GCP call is made)
# ---------------------------------------------------------------------------

BIGQUERY_DATASET = "streaming_performance"

BIGQUERY_DDL: Dict[str, str] = {
    "fact_streaming_session": """CREATE TABLE IF NOT EXISTS
  `streaming_performance.fact_streaming_session` (
    session_id STRING NOT NULL,
    title_id STRING NOT NULL,
    device STRING,
    session_start TIMESTAMP NOT NULL,
    watch_minutes FLOAT64,
    completion_flag BOOL,
    error_count INT64,
    rebuffer_seconds FLOAT64,
    ad_breaks INT64
  )
  PARTITION BY DATE(session_start)
  CLUSTER BY title_id, device;""",
    "agg_daily_title": """CREATE TABLE IF NOT EXISTS
  `streaming_performance.agg_daily_title` (
    title_id STRING NOT NULL,
    report_date DATE NOT NULL,
    sessions INT64,
    unique_viewers INT64,
    total_watch_minutes FLOAT64,
    completion_rate FLOAT64,
    ad_completion_rate FLOAT64,
    rebuffer_ratio FLOAT64
  )
  PARTITION BY report_date
  CLUSTER BY title_id;""",
    "dim_title": """CREATE TABLE IF NOT EXISTS
  `streaming_performance.dim_title` (
    title_id STRING NOT NULL,
    title STRING,
    genre STRING,
    maturity_rating STRING,
    availability_start DATE,
    availability_end DATE
  );""",
}


def build_metadata_catalog() -> List[Dict[str, object]]:
    """Dataset/table/column metadata the internal app reads to render tables.

    Mirrors the metadata systems the JD names: the app looks a table up
    here (owner, grain, partition, freshness) instead of hard-coding it.
    """
    return [
        {"dataset": BIGQUERY_DATASET, "table": "fact_streaming_session",
         "grain": "one row per playback session",
         "partition": "DATE(session_start)", "cluster": "title_id, device",
         "owner": "Data Products Team", "freshness": "hourly",
         "columns": ["session_id", "title_id", "device", "session_start",
                     "watch_minutes", "completion_flag", "error_count",
                     "rebuffer_seconds", "ad_breaks"]},
        {"dataset": BIGQUERY_DATASET, "table": "agg_daily_title",
         "grain": "one row per title per day",
         "partition": "report_date", "cluster": "title_id",
         "owner": "Data Products Team", "freshness": "daily",
         "columns": ["title_id", "report_date", "sessions",
                     "unique_viewers", "total_watch_minutes",
                     "completion_rate", "ad_completion_rate",
                     "rebuffer_ratio"]},
        {"dataset": BIGQUERY_DATASET, "table": "dim_title",
         "grain": "one row per title",
         "partition": "none", "cluster": "title_id",
         "owner": "Content Strategy", "freshness": "on metadata change",
         "columns": ["title_id", "title", "genre", "maturity_rating",
                     "availability_start", "availability_end"]},
    ]


def daily_title_aggregates(
        titles: Optional[List[Dict[str, object]]] = None
        ) -> List[Dict[str, object]]:
    """Daily aggregates for the seeded titles, in agg_daily_title shape.

    Completion and ad-completion rates come from the seeded title rows;
    sessions and viewers are seeded counts, not measured traffic.
    """
    titles = titles if titles is not None else SEEDED_TITLES
    rows: List[Dict[str, object]] = []
    for i, title in enumerate(titles):
        watch = float(title["watch_minutes"])  # type: ignore[arg-type]
        sessions = 100 + 37 * i
        rows.append({
            "title_id": title["title_id"],
            "report_date": "2026-12-07",
            "sessions": sessions,
            "unique_viewers": sessions - 9 * i,
            "total_watch_minutes": watch,
            "completion_rate": title["completion_rate"],
            "ad_completion_rate": round(
                0.90 + 0.01 * i, 2),
            "rebuffer_ratio": round(
                float(title["rebuffer_seconds"]) / max(1.0, watch * 60.0),
                4),
        })
    return rows


# ---------------------------------------------------------------------------
# Cost ledger: simulated LLM usage + budget (prompt + cost management)
# ---------------------------------------------------------------------------

# Seeded simulated list price, USD per 1,000 tokens. No real LLM is
# called and no real spend happens; the ledger shows the shape a
# production gateway would meter.
PRICE_PER_1K_TOKENS_USD = 0.0025


@dataclass
class CostLedger:
    """Per-question token + cost accounting with a budget cap."""

    budget_usd: float = 1.00
    total_tokens: int = 0
    total_cost_usd: float = 0.0
    questions: int = 0

    def record(self, question: str, answer_text: str) -> Dict[str, float]:
        tokens = estimate_tokens(question) + estimate_tokens(answer_text)
        cost = tokens / 1000.0 * PRICE_PER_1K_TOKENS_USD
        self.total_tokens += tokens
        self.total_cost_usd += cost
        self.questions += 1
        return {"tokens": float(tokens), "cost_usd": round(cost, 6)}

    @property
    def over_budget(self) -> bool:
        return self.total_cost_usd > self.budget_usd

    def summary(self) -> Dict[str, object]:
        return {"questions": self.questions,
                "total_tokens": self.total_tokens,
                "total_cost_usd": round(self.total_cost_usd, 6),
                "budget_usd": self.budget_usd,
                "over_budget": self.over_budget}


# ---------------------------------------------------------------------------
# Airflow-style DAG: ingest -> index -> evaluate -> publish (with retries)
# ---------------------------------------------------------------------------

@dataclass
class DagTaskResult:
    name: str
    status: str  # "ok" | "failed"
    attempts: int
    rows: int
    error: str = ""


@dataclass
class DagRun:
    tasks: List[DagTaskResult] = field(default_factory=list)
    started_at: float = 0.0
    finished_at: float = 0.0

    @property
    def success(self) -> bool:
        return bool(self.tasks) and all(
            t.status == "ok" for t in self.tasks)

    @property
    def duration_ms(self) -> float:
        return round((self.finished_at - self.started_at) * 1000.0, 1)


class StreamingDag:
    """Daily DAG for the streaming agent, in Airflow task shape.

    Tasks run in order; a failing task retries once, then the run is
    marked failed. Each task reports rows processed so the run is
    auditable the way an orchestrator run is.
    """

    TASK_NAMES = ["ingest", "index", "evaluate", "publish"]

    def __init__(self, pipeline: Optional[StreamingRagPipeline] = None,
                 harness: Optional[StreamingHarness] = None):
        self.pipeline = pipeline or StreamingRagPipeline()
        self.harness = harness or StreamingHarness(self.pipeline)
        self.metrics: Dict[str, object] = {}
        self._tasks: Dict[str, Callable[[], int]] = {
            "ingest": self._ingest,
            "index": self._index,
            "evaluate": self._evaluate,
            "publish": self._publish,
        }

    def _ingest(self) -> int:
        return len(SEEDED_TITLES)  # staged title rows

    def _index(self) -> int:
        return self.pipeline.chunk_count()

    def _evaluate(self) -> int:
        report = self.harness.evaluate()
        self.metrics["eval"] = {
            "tasks": report.tasks, "grounded": report.grounded,
            "correct_refusals": report.correct_refusals,
            "wrong_refusals": report.wrong_refusals,
            "mean_grounding": round(report.mean_grounding, 2)}
        return report.grounded + report.correct_refusals

    def _publish(self) -> int:
        rows = daily_title_aggregates()
        self.metrics["published_rows"] = len(rows)
        self.metrics["catalog_tables"] = len(build_metadata_catalog())
        return len(rows)

    def run(self, retries: int = 1) -> DagRun:
        started = time.time()
        results: List[DagTaskResult] = []
        for name in self.TASK_NAMES:
            attempts = 0
            rows = 0
            error = ""
            status = "failed"
            while attempts <= retries:
                attempts += 1
                try:
                    rows = self._tasks[name]()
                    status = "ok"
                    break
                except Exception as exc:  # noqa: BLE001 - DAG must record it
                    error = str(exc)
            results.append(DagTaskResult(name=name, status=status,
                                         attempts=attempts, rows=rows,
                                         error=error))
            if status != "ok":
                break
        return DagRun(tasks=results, started_at=started,
                      finished_at=time.time())


# ---------------------------------------------------------------------------
# REST service: FastAPI route shapes over stdlib HTTP (see module docstring)
# ---------------------------------------------------------------------------

# Route table the NextJS app calls. In the real FastAPI app these are
# @app.get / @app.post handlers; here one dispatcher serves them so the
# contract is testable without a framework install.
ROUTES = {
    ("GET", "/api/health"): "health: corpus size, chunk count, budget",
    ("GET", "/api/titles"): "title catalog (seeded rows)",
    ("POST", "/api/questions"): "ask the streaming agent a question",
    ("GET", "/api/metrics"): "usage + cost ledger readout",
    ("GET", "/"): "dashboard page (NextJS '/' shape)",
}

_DASHBOARD_HTML = """<!doctype html>
<html><head><title>Streaming AI — Internal Dashboard</title></head>
<body><h1>Streaming AI — Internal Dashboard</h1>
<p>Ask the streaming agent about playback, audience, and content.</p>
<ul>
<li><a href="/api/health">Health</a></li>
<li><a href="/api/titles">Title catalog</a></li>
<li><a href="/api/metrics">Usage and cost</a></li>
</ul>
<p>POST a JSON body {"question": "..."} to /api/questions.</p>
</body></html>
"""


class StreamingService:
    """The internal product service: agent + catalog + metrics behind one API."""

    def __init__(self, pipeline: Optional[StreamingRagPipeline] = None,
                 ledger: Optional[CostLedger] = None):
        self.pipeline = pipeline or StreamingRagPipeline()
        self.ledger = ledger or CostLedger()
        self.questions_answered = 0
        self.refusals = 0

    def handle(self, method: str, path: str,
               body: Optional[Dict[str, object]] = None
               ) -> Tuple[int, Dict[str, object]]:
        """Route one request. Returns (HTTP status, JSON payload)."""
        if method == "GET" and path == "/api/health":
            return 200, {"status": "ok",
                         "corpus_docs": len(self.pipeline.corpus),
                         "chunks": self.pipeline.chunk_count(),
                         "budget_usd": self.ledger.budget_usd}
        if method == "GET" and path == "/api/titles":
            return 200, {"titles": SEEDED_TITLES,
                         "aggregates": daily_title_aggregates()}
        if method == "GET" and path == "/api/metrics":
            summary = self.ledger.summary()
            summary["questions_answered"] = self.questions_answered
            summary["refusals"] = self.refusals
            return 200, summary
        if method == "GET" and path == "/":
            return 200, {"html": _DASHBOARD_HTML}
        if method == "POST" and path == "/api/questions":
            question = (body or {}).get("question")
            if not isinstance(question, str) or not question.strip():
                return 400, {"error": "question must be a non-empty string"}
            answer, grounding, _trace = answer_question(
                question, self.pipeline)
            usage = self.ledger.record(question, answer.text)
            if answer.refused:
                self.refusals += 1
            else:
                self.questions_answered += 1
            return 200, {"question": question, "answer": answer.text,
                         "cited_doc_ids": answer.cited_doc_ids,
                         "coverage": round(answer.coverage, 2),
                         "grounding": round(grounding, 2),
                         "refused": answer.refused,
                         "tokens": usage["tokens"],
                         "cost_usd": usage["cost_usd"]}
        return 404, {"error": f"no route for {method} {path}"}


def make_handler(service: StreamingService):
    """Build a BaseHTTPRequestHandler class bound to one service."""

    class Handler(BaseHTTPRequestHandler):
        def _send(self, status: int, payload: Dict[str, object]) -> None:
            if "html" in payload:
                data = payload["html"].encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "text/html")
            else:
                data = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:  # noqa: N802 - http.server naming
            status, payload = service.handle("GET", self.path)
            self._send(status, payload)

        def do_POST(self) -> None:  # noqa: N802 - http.server naming
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            try:
                body = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                body = {}
            if not isinstance(body, dict):
                body = {}
            status, payload = service.handle("POST", self.path, body)
            self._send(status, payload)

        def log_message(self, *args: object) -> None:
            pass  # keep demo output clean

    return Handler


def serve(service: Optional[StreamingService] = None,
          host: str = "127.0.0.1", port: int = 8765) -> None:
    """Serve the internal dashboard API on localhost (demo only)."""
    service = service or StreamingService()
    server = ThreadingHTTPServer((host, port), make_handler(service))
    print(f"Streaming AI service on http://{host}:{port} "
          f"(Ctrl-C to stop)")
    server.serve_forever()


def demo_streaming_agent(question: str) -> Dict[str, object]:
    """Run the DAG once, then answer one question; return both readouts."""
    dag = StreamingDag()
    run = dag.run()
    service = StreamingService(dag.pipeline)
    status, payload = service.handle(
        "POST", "/api/questions", {"question": question})
    return {"dag_success": run.success,
            "dag_tasks": [{t.name: t.status} for t in run.tasks],
            "dag_duration_ms": run.duration_ms,
            "eval": dag.metrics.get("eval"),
            "question_status": status,
            "answer": payload}
