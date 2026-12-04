"""Conversation memory: short-term working memory + long-term episodic memory.

Short-term memory holds the current run's turns (capped, most-recent-first).
Long-term memory keeps past turns per agent and tenant; recall ranks by
token overlap with a recency bonus and never returns another tenant's
episodes — tenant isolation is enforced at recall time, not just at write.
"""
from __future__ import annotations

import re


class Memory:
    def __init__(self, short_term_capacity: int = 10) -> None:
        self._short_term: list[dict[str, str]] = []
        self._long_term: list[dict[str, object]] = []
        self._capacity = short_term_capacity
        self._seq = 0

    def add_turn(self, agent_id: str, tenant: str, role: str, text: str) -> None:
        self._seq += 1
        turn = {"agent_id": agent_id, "tenant": tenant, "role": role,
                "text": text, "seq": self._seq}
        self._short_term.append(turn)
        self._short_term = self._short_term[-self._capacity:]
        self._long_term.append(turn)

    def short_term(self) -> list[dict[str, str]]:
        return list(self._short_term)

    def recall(self, agent_id: str, tenant: str, query: str,
               top_k: int = 3) -> list[dict[str, object]]:
        """Recall past turns for this agent and tenant only."""
        words = set(re.findall(r"[a-z0-9]+", query.lower()))
        if not words:
            return []
        scored = []
        for turn in self._long_term:
            if turn["agent_id"] != agent_id or turn["tenant"] != tenant:
                continue
            turn_words = set(re.findall(r"[a-z0-9]+", str(turn["text"]).lower()))
            overlap = len(words & turn_words)
            if overlap:
                recency = int(turn["seq"]) / max(self._seq, 1)
                scored.append((overlap + 0.1 * recency, turn))
        scored.sort(key=lambda row: row[0], reverse=True)
        return [turn for _, turn in scored[:top_k]]

    def summarise(self, agent_id: str, tenant: str) -> str:
        turns = [t for t in self._long_term
                 if t["agent_id"] == agent_id and t["tenant"] == tenant]
        if not turns:
            return "No conversation history."
        lines = [f"{t['role']}: {t['text']}" for t in turns[-5:]]
        return f"{len(turns)} turns remembered. Recent:\n" + "\n".join(lines)
