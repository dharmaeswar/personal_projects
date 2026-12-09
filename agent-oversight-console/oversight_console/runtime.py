"""Simulated long-running agent runtime.

A long-horizon agent task is a sequence of steps, each calling a tool
(search, read, draft, verify, ...).  Every step can stall for one of four
reasons; a stalled step is retried once with a clarification fix, and the
task fails if the retry stalls too.  All randomness comes from a seeded
``random.Random`` so runs are reproducible, and no step sleeps — latency and
cost are recorded, not waited on.

This is a simulation: no real model, no real tools, no real users.  It
exists to exercise the product surface (runtime, oversight, diagnostics,
metrics, dashboard) with honest, seeded data.
"""

from __future__ import annotations

import random

STALL_REASONS = (
    "ambiguous_instruction",
    "tool_failure",
    "context_loop",
    "missing_data",
)

# (step name, tool, base stall probability, stall reason if it stalls)
TASK_TEMPLATES = {
    "research-brief": [
        ("gather sources", "search", 0.10, "ambiguous_instruction"),
        ("read source documents", "read_doc", 0.15, "missing_data"),
        ("draft brief sections", "draft", 0.10, "context_loop"),
        ("verify cited facts", "verify", 0.20, "tool_failure"),
        ("revise and finalise", "draft", 0.10, "ambiguous_instruction"),
        ("publish brief", "publish", 0.05, "tool_failure"),
    ],
    "vendor-onboarding": [
        ("collect vendor documents", "read_doc", 0.15, "missing_data"),
        ("check compliance fields", "verify", 0.20, "ambiguous_instruction"),
        ("draft onboarding summary", "draft", 0.10, "context_loop"),
        ("request missing items", "search", 0.15, "tool_failure"),
        ("file vendor record", "publish", 0.05, "tool_failure"),
    ],
    "quarterly-report": [
        ("pull quarterly figures", "search", 0.10, "tool_failure"),
        ("reconcile figures", "verify", 0.20, "missing_data"),
        ("draft report sections", "draft", 0.10, "context_loop"),
        ("check figures against sources", "verify", 0.15, "ambiguous_instruction"),
        ("build charts", "draft", 0.10, "tool_failure"),
        ("publish report", "publish", 0.05, "tool_failure"),
    ],
}


def _run_step(rng: random.Random, name: str, tool: str, stall_prob: float,
              stall_reason: str, fixed: bool) -> dict:
    """Run one step. ``fixed`` halves the stall probability (the shipped fix)."""
    prob = stall_prob / 2.0 if fixed else stall_prob
    stalled = rng.random() < prob
    latency_s = round(rng.uniform(0.5, 4.0), 2)
    tokens = rng.randint(800, 6000)
    step = {
        "name": name,
        "tool": tool,
        "status": "stalled" if stalled else "done",
        "stall_reason": stall_reason if stalled else None,
        # Reason the step nearly failed on, kept when a retry recovers it:
        # discovery uses this to group near-misses monitoring never sees.
        "near_miss_reason": None,
        "retried": False,
        "latency_s": latency_s,
        "tokens": tokens,
    }
    if stalled:
        # One retry with a clarification; the retry stalls at half the rate.
        step["retried"] = True
        retry_stalled = rng.random() < prob / 2.0
        step["latency_s"] = round(step["latency_s"] + rng.uniform(0.5, 4.0), 2)
        step["tokens"] += rng.randint(400, 3000)
        if not retry_stalled:
            step["status"] = "done"
            step["stall_reason"] = None
            step["near_miss_reason"] = stall_reason
    return step


def run_task(task_id: str, template: str, seed: int, fixed: bool = False) -> dict:
    """Run one long-horizon task to completion or failure.

    Returns a JSON-serialisable dict with the step trace, outcome, totals.
    """
    if template not in TASK_TEMPLATES:
        raise ValueError(f"unknown task template: {template!r}")
    rng = random.Random(seed)
    steps = []
    failed_at = None
    for name, tool, stall_prob, stall_reason in TASK_TEMPLATES[template]:
        step = _run_step(rng, name, tool, stall_prob, stall_reason, fixed)
        steps.append(step)
        if step["status"] == "stalled":
            failed_at = name
            break
    return {
        "task_id": task_id,
        "template": template,
        "seed": seed,
        "fixed": fixed,
        "status": "failed" if failed_at else "done",
        "failed_at": failed_at,
        "steps": steps,
        "total_latency_s": round(sum(s["latency_s"] for s in steps), 2),
        "total_tokens": sum(s["tokens"] for s in steps),
        "cost_usd": round(sum(s["tokens"] for s in steps) * 0.000005, 4),
    }


def run_batch(template: str, count: int, seed: int, fixed: bool = False) -> list:
    """Run ``count`` tasks of one template with consecutive seeds."""
    return [
        run_task(f"{template}-{i + 1}", template, seed + i, fixed)
        for i in range(count)
    ]
