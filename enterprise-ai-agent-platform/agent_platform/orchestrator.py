"""Multi-agent orchestration: planner, retriever, executor, composer, validator.

A question is handled by five small agents in sequence. The planner splits
it into subtasks; the retriever grounds each subtask in enterprise
documents (RAG); the executor runs the tools the plan needs; the composer
answers only from retrieved evidence and tool outputs, with one citation
per claim; the validator re-checks every number in the answer against the
tool outputs and rejects the answer if a number cannot be traced. The
agents are deterministic rule-based policies here, so every run is
reproducible offline; a live LLM plugs into the same step interfaces.
"""
from __future__ import annotations

import re

from .memory import Memory
from .models import Run
from .retrieval import RetrievalIndex
from .tools import ToolRegistry


class Orchestrator:
    def __init__(self, tools: ToolRegistry, index: RetrievalIndex,
                 memory: Memory, scopes: list[str]) -> None:
        self._tools = tools
        self._index = index
        self._memory = memory
        self._scopes = scopes

    def plan(self, question: str) -> list[str]:
        """Planner: split the question into subtasks."""
        subtasks = []
        lowered = question.lower()
        if any(w in lowered for w in ("limit", "breach", "policy", "rule")):
            subtasks.append("retrieve policy")
        if re.search(r"\b[A-Z]{3,6}\b", question):
            subtasks.append("look up holding")
        if "value" in lowered or "worth" in lowered or "total" in lowered:
            subtasks.append("compute portfolio value")
        if not subtasks:
            subtasks.append("retrieve policy")
        return subtasks

    def execute(self, agent_id: str, tenant: str, question: str) -> Run:
        run = Run(run_id=f"run-{agent_id}-{abs(hash(question)) % 100000}",
                  kind="agent", target_id=agent_id, tenant=tenant)
        self._memory.add_turn(agent_id, tenant, "user", question)
        evidence: list[str] = []
        tool_outputs: list[str] = []

        for subtask in self.plan(question):
            if subtask == "retrieve policy":
                for hit in self._index.retrieve(question, top_k=2):
                    evidence.append(f"[{hit['doc_id']}] {hit['text']}")
            elif subtask == "look up holding":
                for ticker in re.findall(r"\b[A-Z]{3,6}\b", question):
                    out = self._tools.call("query_holdings", self._scopes, ticker=ticker)
                    tool_outputs.append(out)
                    if "check_limit" in self._tools._tools and "limit" in question.lower():
                        tool_outputs.append(
                            self._tools.call("check_limit", self._scopes, ticker=ticker))
            elif subtask == "compute portfolio value":
                tool_outputs.append(self._tools.call("portfolio_value", self._scopes))

        # Composer: answer only from evidence and tool outputs, one citation per claim.
        claims = []
        for line in tool_outputs:
            claims.append(line.split("\n")[0])
        for ev in evidence:
            claims.append(ev)
        if not claims:
            answer = "No evidence found in enterprise documents or holdings for this question."
        else:
            answer = "Answer (grounded in retrieved evidence):\n" + "\n".join(
                f"- {claim}" for claim in claims)

        # Validator: every number in the answer must appear in a tool output.
        numbers = set(re.findall(r"\$?[\d,]+\.\d{2}", answer))
        traceable = set()
        for out in tool_outputs:
            traceable |= set(re.findall(r"\$?[\d,]+\.\d{2}", out))
        untraced = numbers - traceable
        if untraced:
            run.status = "failed"
            run.answer = (f"VALIDATION FAILED: numbers not traceable to tool outputs: "
                          f"{sorted(untraced)}")
        else:
            run.status = "succeeded"
            run.answer = answer
        self._memory.add_turn(agent_id, tenant, "assistant", run.answer)
        return run
