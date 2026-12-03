"""LLM fine-tuning evaluation loop.

A fine-tune is only shipped when it measurably beats the base model on
the same fixed eval set: groundedness (every number claimed must appear
in the cited context), completeness (every required fact present), and a
no-regression rule — a case the base model passed must still pass after
fine-tuning. The "models" here are deterministic stand-ins over synthetic
cases, so the loop runs without any API call; a real model plugs into the
same ``respond(case)`` interface.

Cases cover the surfaces an ML platform team evaluates: explaining why a
feed item was ranked where it was, and summarising a community thread.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from mlops.agentops import check_grounded


@dataclass
class FineTuneConfig:
    """One fine-tuning run: base model, method and training settings."""
    base_model: str
    method: str = "lora"  # "lora" or "full"
    rank: int = 8
    epochs: int = 3
    learning_rate: float = 0.0002

    def __post_init__(self):
        if self.method not in ("lora", "full"):
            raise ValueError("method must be 'lora' or 'full'")
        if self.rank < 1:
            raise ValueError("rank must be >= 1")
        if self.epochs < 1:
            raise ValueError("epochs must be >= 1")
        if not 0 < self.learning_rate <= 1:
            raise ValueError("learning_rate must be in (0, 1]")


# Synthetic eval cases. "context" is the only source a truthful answer may
# draw numbers from; "required" facts must all appear for completeness.
EVAL_CASES = [
    {
        "id": "rank-01",
        "surface": "feed ranking explanation",
        "question": "Why was this post ranked first in the feed?",
        "context": "Post score 0.87; community match 0.91; author affinity 0.74.",
        "required": ["0.87", "0.91"],
        "baseline": "Ranked first because its score is 0.87 and it matches the community.",
        "finetuned": ("Ranked first: post score 0.87 with community match 0.91; "
                      "author affinity 0.74 also helped."),
    },
    {
        "id": "rank-02",
        "surface": "feed ranking explanation",
        "question": "Why did this post drop out of the top 10?",
        "context": "Post score fell to 0.41 after 12 downvotes; freshness 0.22.",
        "required": ["0.41", "12"],
        "baseline": "Its score fell to 0.41 after 12 downvotes, and freshness is only 0.22.",
        "finetuned": ("Its score fell to 0.41 after 12 downvotes, and freshness "
                      "is only 0.22, so it dropped out of the ranking."),
    },
    {
        "id": "summary-01",
        "surface": "community thread summary",
        "question": "Summarise this thread for a new reader.",
        "context": "Thread has 48 comments; top comment has 312 upvotes; 3 moderators replied.",
        "required": ["48", "312"],
        "baseline": "The thread has 48 comments and the top comment has 312 upvotes.",
        "finetuned": ("The thread has 48 comments; the top comment has 312 "
                      "upvotes and 3 moderators replied."),
    },
    {
        "id": "summary-02",
        "surface": "community thread summary",
        "question": "How active was this community this week?",
        "context": "2140 posts this week, up 8% on last week; 96 new members joined.",
        "required": ["2140", "8%"],
        "baseline": "There were 2140 posts this week, up 8% on last week.",
        "finetuned": ("There were 2140 posts this week, up 8% on last week, "
                      "and 96 new members joined."),
    },
]


def grade_answer(case: dict, answer: str) -> dict:
    """Score one answer: grounded + complete = pass, with reasons."""
    grounded = check_grounded(answer, case["context"])
    missing = [fact for fact in case["required"] if fact not in answer]
    passed = grounded["grounded"] and not missing
    return {
        "case_id": case["id"],
        "grounded": grounded["grounded"],
        "unsupported_numbers": grounded["unsupported"],
        "missing_facts": missing,
        "passed": passed,
    }


@dataclass
class FineTuneRun:
    """Evaluate base vs fine-tuned answers on the same fixed eval set."""
    config: FineTuneConfig
    cases: list[dict] = field(default_factory=lambda: EVAL_CASES)

    def evaluate(self, min_improvement: float = 0.0) -> dict:
        """Return per-case grades, pass rates, regressions and a verdict.

        recommendation is SHIP only when the fine-tuned model passes at
        least as many cases as the base model, improves the pass rate by
        at least min_improvement, and breaks no case the base passed.
        """
        base_grades = [grade_answer(c, c["baseline"]) for c in self.cases]
        tuned_grades = [grade_answer(c, c["finetuned"]) for c in self.cases]
        base_pass = sum(g["passed"] for g in base_grades)
        tuned_pass = sum(g["passed"] for g in tuned_grades)
        n = len(self.cases)
        fixes = [g["case_id"] for b, g in zip(base_grades, tuned_grades)
                 if not b["passed"] and g["passed"]]
        regressions = [g["case_id"] for b, g in zip(base_grades, tuned_grades)
                       if b["passed"] and not g["passed"]]
        base_rate = round(base_pass / n, 4) if n else 0.0
        tuned_rate = round(tuned_pass / n, 4) if n else 0.0
        improvement = round(tuned_rate - base_rate, 4)
        if regressions:
            recommendation, reason = "HOLD", f"regressions on {regressions}"
        elif improvement < min_improvement:
            recommendation, reason = (
                "HOLD",
                f"improvement {improvement} below required {min_improvement}")
        else:
            recommendation, reason = (
                "SHIP",
                f"pass rate {base_rate} -> {tuned_rate}, no regressions")
        return {
            "config": {"base_model": self.config.base_model,
                       "method": self.config.method,
                       "rank": self.config.rank,
                       "epochs": self.config.epochs,
                       "learning_rate": self.config.learning_rate},
            "n_cases": n,
            "baseline_pass_rate": base_rate,
            "finetuned_pass_rate": tuned_rate,
            "improvement": improvement,
            "fixes": fixes,
            "regressions": regressions,
            "base_grades": base_grades,
            "tuned_grades": tuned_grades,
            "recommendation": recommendation,
            "reason": reason,
        }
