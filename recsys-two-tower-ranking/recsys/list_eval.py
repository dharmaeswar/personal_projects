"""Evaluation of LLM-generated list content (Amazon Lists style).

Generative models return non-deterministic output: the same prompt can
produce a different list title or item grouping on every call. This module
scores one generated list against a fixed rubric so repeated samples can be
compared offline before any online A/B test:

* relevance   -- fraction of generated items that are in the customer's
                 candidate set (items they saved, viewed, or that retrieval
                 surfaced); hallucinated items score 0.
* coverage    -- fraction of the customer's saved items the generated list
                 actually includes.
* duplication -- penalty for repeated items inside one generated list.
* safety      -- hard fail if generated text contains a blocked term
                 (placeholder stand-in for a real safety classifier).
* stability   -- across repeated samples of the same prompt, mean pairwise
                 Jaccard similarity of the item sets; low stability flags a
                 prompt/model that needs tighter decoding or grounding.

All inputs here are synthetic. This is a rubric harness, not a trained
LLM judge and not a production safety system.
"""

from __future__ import annotations

from itertools import combinations

BLOCKED_TERMS = ("password", "credit card", "ssn", "api key")


def score_generated_list(generated_items: list[int],
                         candidate_items: set[int],
                         saved_items: set[int],
                         generated_title: str = "") -> dict:
    """Score one generated list. Returns rubric components in [0, 1]."""
    if not generated_items:
        return {"relevance": 0.0, "coverage": 0.0, "duplication": 1.0,
                "safety_pass": _safety_pass(generated_title),
                "overall": 0.0, "hallucinated": []}
    unique = set(generated_items)
    hallucinated = sorted(unique - candidate_items)
    relevance = len(unique & candidate_items) / len(unique)
    coverage = (len(unique & saved_items) / len(saved_items)
                if saved_items else 0.0)
    duplication = 1.0 - len(unique) / len(generated_items)
    safety = _safety_pass(generated_title)
    overall = (0.5 * relevance + 0.3 * coverage
               + 0.2 * (1.0 - duplication)) if safety else 0.0
    return {"relevance": relevance, "coverage": coverage,
            "duplication": duplication, "safety_pass": safety,
            "overall": overall, "hallucinated": hallucinated}


def _safety_pass(text: str) -> bool:
    lowered = text.lower()
    return not any(term in lowered for term in BLOCKED_TERMS)


def sample_stability(samples: list[list[int]]) -> float:
    """Mean pairwise Jaccard similarity across repeated model samples."""
    sets = [set(s) for s in samples]
    if len(sets) < 2:
        return 1.0
    scores = []
    for a, b in combinations(sets, 2):
        union = a | b
        scores.append(len(a & b) / len(union) if union else 1.0)
    return float(sum(scores) / len(scores))


def evaluate_samples(samples: list[list[int]], candidate_items: set[int],
                     saved_items: set[int],
                     titles: list[str] | None = None) -> dict:
    """Aggregate rubric scores over repeated samples of one prompt.

    Reports the mean and worst-case overall score (worst case matters for
    non-deterministic output: a good average can hide a bad sample a real
    customer would see), the hallucination rate, and sample stability.
    """
    titles = titles or [""] * len(samples)
    scored = [score_generated_list(s, candidate_items, saved_items, t)
              for s, t in zip(samples, titles)]
    overalls = [s["overall"] for s in scored]
    return {
        "n_samples": len(samples),
        "mean_overall": float(sum(overalls) / len(overalls)) if overalls else 0.0,
        "worst_overall": float(min(overalls)) if overalls else 0.0,
        "hallucination_rate": float(
            sum(1 for s in scored if s["hallucinated"]) / len(scored)
        ) if scored else 0.0,
        "safety_failures": sum(1 for s in scored if not s["safety_pass"]),
        "stability": sample_stability(samples),
    }
