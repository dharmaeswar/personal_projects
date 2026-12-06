"""Agentic workflow over the GraphRAG + MCP tool layer.

An event-driven agent loop for the John Hancock Data Scientist, AI &
Generative AI role (JR26111144): a question arrives as an event, the
agent plans structured tool calls against the MCP tool surface, drafts
a grounded answer, and routes it through a human-in-the-loop review
gate before anything is published.

Loop: question_received -> plan_ready -> tool_called (one event per
structured tool call) -> draft_ready -> review_required -> review_decided
-> published | refused | rejected. Every step is appended to a run trace
with the tool/workflow version, so a run is replayable and auditable —
the LLMOps/AgentOps side of the same workflow (prompt and tool versions,
evaluation inputs, groundedness gate, rollout decision) in miniature.

Human-in-the-loop: a draft is publishable on its own only when it is
grounded in retrieved evidence AND carries no regulated figure (a fee,
charge, percentage, or dollar amount from insurance product text). Any
draft with a regulated figure, or with only text-level evidence and no
graph facts, waits for a human reviewer. The reviewer is a callable
returning True (approve) or False (reject); with no reviewer supplied
the run stays in `awaiting_review` — it never self-publishes.

The answer composer is the same deterministic extractive stand-in as
GraphRAG.ask; a real LLM plugs into the same `retrieve -> compose`
interface and its drafts would pass through the same groundedness and
review gates. All data is synthetic and seeded; no real insurer data.
"""

import re
import time

from .graphrag import GraphRAG, find_entities
from .mcp_server import TOOLS, DataProductMCPServer

WORKFLOW_VERSION = "1.0.0"

# A figure that changes what a customer pays or is promised needs a human.
REGULATED_RE = re.compile(r"\b(fee|charge|percent|per cent|dollars?)\b", re.I)
NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")


def _numbers(text):
    return set(NUMBER_RE.findall(text or ""))


def groundedness_check(answer, evidence_texts):
    """Every number the draft cites must appear in the retrieved evidence.

    Returns {"grounded": bool, "ungrounded_numbers": [...]}. A draft that
    cites a number with no source match is blocked from publishing.
    """
    cited = _numbers(answer)
    evidence = _numbers(" ".join(evidence_texts))
    ungrounded = sorted(cited - evidence, key=lambda n: (float(n), n))
    return {"grounded": not ungrounded, "ungrounded_numbers": ungrounded}


def _structured_tool_call(tool, arguments, result, citations):
    """Validate a tool call into its structured output record."""
    if tool not in {t["name"] for t in TOOLS}:
        raise ValueError(f"unknown tool: {tool}")
    if not isinstance(arguments, dict):
        raise ValueError("tool arguments must be a dict")
    return {
        "tool": tool,
        "arguments": arguments,
        "status": "ok",
        "result_summary": _summarise(result),
        "citations": sorted(set(citations)),
    }


def _summarise(result):
    if isinstance(result, dict) and "answer" in result:
        if result.get("refused"):
            return f"refused: {result.get('reason', '')[:120]}"
        return f"answer with {len(result.get('citations', []))} citations"
    if isinstance(result, list):
        return f"{len(result)} passages"
    if isinstance(result, dict) and "facts" in result:
        return f"{len(result['facts'])} facts (found={result.get('found')})"
    return str(result)[:120]


class AgentWorkflow:
    """Event-driven agent loop over the MCP tool surface."""

    def __init__(self, docs=None):
        self.server = DataProductMCPServer(docs)
        self.rag = self.server.rag

    def _trace(self, run, event, detail=""):
        run["trace"].append({
            "step": len(run["trace"]) + 1,
            "event": event,
            "detail": detail,
            "workflow_version": WORKFLOW_VERSION,
        })

    def _plan(self, question):
        """Plan structured tool calls: facts first when entities are known,
        then passages, then a grounded draft from ask_data_product."""
        entities = find_entities(question, self.rag.graph)
        plan = []
        for entity in entities:
            plan.append(("get_product_facts", {"entity": entity}))
        plan.append(("search_products", {"question": question, "k": 3}))
        plan.append(("ask_data_product", {"question": question}))
        return plan, entities

    def run(self, question, reviewer=None):
        """Run one question through the loop. `reviewer` is an optional
        callable taking the draft record and returning True/False."""
        started = time.monotonic()
        run = {
            "question": question,
            "workflow_version": WORKFLOW_VERSION,
            "tool_calls": [],
            "trace": [],
            "status": "refused",
            "answer": None,
            "citations": [],
            "groundedness": {"grounded": True, "ungrounded_numbers": []},
            "review": {"required": False, "decision": None},
        }
        self._trace(run, "question_received", question)
        plan, entities = self._plan(question)
        self._trace(run, "plan_ready",
                    f"{len(plan)} tool calls; entities={entities or 'none'}")

        draft = None
        evidence_texts = []
        for tool, arguments in plan:
            result = self.server.call(tool, **arguments)
            if tool == "ask_data_product":
                draft = result
                citations = result.get("citations", [])
                if result.get("answer"):
                    evidence_texts.append(result["answer"])
            elif tool == "search_products":
                citations = [p["chunk_id"] for p in result]
                evidence_texts.extend(p["text"] for p in result)
            else:  # get_product_facts
                citations = []
                evidence_texts.extend(result.get("facts", []))
            record = _structured_tool_call(tool, arguments, result, citations)
            run["tool_calls"].append(record)
            self._trace(run, "tool_called",
                        f"{tool} -> {record['result_summary']}")

        if draft is None or draft.get("refused"):
            run["status"] = "refused"
            run["answer"] = None
            self._trace(run, "refused",
                        draft.get("reason", "") if draft else "no draft")
            run["elapsed_seconds"] = round(time.monotonic() - started, 3)
            return run

        run["answer"] = draft["answer"]
        run["citations"] = draft["citations"]
        evidence = list(evidence_texts)
        check = groundedness_check(draft["answer"], evidence)
        run["groundedness"] = check
        self._trace(run, "draft_ready",
                    f"grounded={check['grounded']}; "
                    f"citations={len(draft['citations'])}")

        needs_review = (
            not check["grounded"]
            or bool(REGULATED_RE.search(draft["answer"]))
            or not entities  # text-only evidence, no graph facts, needs a human eye
        )
        run["review"]["required"] = needs_review
        self._trace(run, "review_required" if needs_review else "review_skipped",
                    f"regulated_figure={bool(REGULATED_RE.search(draft['answer']))}; "
                    f"grounded={check['grounded']}; graph_entities={bool(entities)}")

        if not needs_review:
            run["status"] = "published"
            self._trace(run, "published", "grounded, non-regulated, graph-backed")
            run["elapsed_seconds"] = round(time.monotonic() - started, 3)
            return run

        if reviewer is None:
            run["status"] = "awaiting_review"
            self._trace(run, "review_decided", "no reviewer supplied; held")
            run["elapsed_seconds"] = round(time.monotonic() - started, 3)
            return run

        decision = bool(reviewer(run))
        run["review"]["decision"] = "approved" if decision else "rejected"
        if decision and check["grounded"]:
            run["status"] = "published"
            self._trace(run, "review_decided", "human approved; published")
        else:
            run["status"] = "rejected"
            reason = ("human rejected"
                      if not decision else "groundedness gate failed")
            self._trace(run, "review_decided", reason)
        run["elapsed_seconds"] = round(time.monotonic() - started, 3)
        return run
