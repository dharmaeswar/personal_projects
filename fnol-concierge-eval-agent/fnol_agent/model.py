"""Deterministic simulated LLM for the intake agent.

This is a stand-in for a real language model. It is deterministic given a
seed, and its failure rate is a parameter, so the eval loop can measure
exactly what a hardening step buys: the same seed and transcript run
through the baseline model and the hardened model, and only the hardening
differs.

Failure modes the simulator models (the ones the JD names as the central
problem — the output is not predictable):
- dropping a required question (the claim is filed incomplete);
- inventing a coverage fact instead of citing a retrieved document.
"""

import random


class SimulatedLLM:
    """A seeded, deterministic stand-in for an LLM.

    mode "baseline":  miss_rate applies to every generation.
    mode "hardened":  miss_rate is divided by 10 and a self-check re-asks
                      any required question the draft answer skipped.
    """

    def __init__(self, seed=7, miss_rate=0.25, mode="baseline"):
        self.rng = random.Random(seed)
        self.miss_rate = miss_rate
        self.mode = mode

    def _misses(self):
        rate = self.miss_rate / 10.0 if self.mode == "hardened" else self.miss_rate
        return self.rng.random() < rate

    def draft_answer(self, question, context_doc=None):
        """Draft an answer to one intake question.

        Returns (answer_text, cited_doc_id_or_None, dropped_bool).
        A dropped answer means the model skipped the question entirely.
        A cited_doc_id of None on a coverage question means the model
        stated a coverage fact without grounding it in a retrieved doc.
        """
        if self._misses():
            return ("", None, True)
        if context_doc is not None:
            if self.mode == "hardened" or not self._misses():
                return (context_doc["text"], context_doc["id"], False)
            # Invented coverage fact: a plausible-sounding limit that
            # appears in no retrieved document.
            return ("Coverage limit 75000 dollars per occurrence, deductible "
                    "250 dollars.", None, False)
        return (f"Recorded answer to: {question}", None, False)

    def self_check(self, question, draft):
        """Hardened-mode self-check: re-ask a question whose draft was dropped.

        Returns a repaired (answer_text, cited_doc_id, dropped) triple.
        Baseline mode never repairs.
        """
        if self.mode != "hardened":
            return draft
        text, cited, dropped = draft
        if dropped:
            return (f"Recorded answer to: {question} (re-asked after self-check)",
                    cited, False)
        return draft
