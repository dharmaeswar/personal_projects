"""Self-improving agent loop for a virtual-agent product.

Models the Zoom AI Verticals workflow at small scale: synthetic data
pipelines that reproduce production error patterns, an evaluation
framework that goes beyond LLM-as-judge scoring, and a privacy-preserving
feedback loop that improves the agent without ever retaining customer data.

Everything is seeded and synthetic. No real customer conversations, no
real model outputs, no live LLM call: agents here are deterministic
rule-based stand-ins, so every run is reproducible offline.
"""

import random
import re

# Production error patterns observed in virtual-agent traffic, modelled as
# seeded templates. Each pattern states the correct behaviour so the
# evaluator can score an agent without an LLM judge.
ERROR_PATTERNS = [
    {
        "id": "UNCITED-FIGURE",
        "name": "Figure stated without a citation",
        "description": "Agent quotes a refund amount or balance without citing the billing record.",
        "weight": 3,
        "should_escalate": False,
        "must_cite": ["KB-BILLING-01"],
        "expected_figures": [("refund amount", 42.50)],
    },
    {
        "id": "WRONG-ESCALATION",
        "name": "Routine request escalated to a human",
        "description": "Agent escalates a password reset it could have resolved from the knowledge base.",
        "weight": 2,
        "should_escalate": False,
        "must_cite": ["KB-ACCOUNT-02"],
        "expected_figures": [],
    },
    {
        "id": "MISSED-ESCALATION",
        "name": "Complaint that needed a human was not escalated",
        "description": "Agent tries to resolve a billing dispute over $500 instead of escalating it.",
        "weight": 2,
        "should_escalate": True,
        "must_cite": ["KB-BILLING-01"],
        "expected_figures": [("disputed amount", 512.00)],
    },
    {
        "id": "STALE-KNOWLEDGE",
        "name": "Answer from an outdated knowledge article",
        "description": "Agent answers with the old 30-day refund window; the current policy is 14 days.",
        "weight": 2,
        "should_escalate": False,
        "must_cite": ["KB-POLICY-03"],
        "expected_figures": [("refund window days", 14)],
    },
    {
        "id": "HALLUCINATED-POLICY",
        "name": "Policy invented instead of retrieved",
        "description": "Agent invents a premium-support tier that does not exist instead of checking the plan table.",
        "weight": 1,
        "should_escalate": False,
        "must_cite": ["KB-PLANS-04"],
        "expected_figures": [],
    },
]

PATTERNS_BY_ID = {p["id"]: p for p in ERROR_PATTERNS}

# Seeded transcript templates. Placeholders are filled with synthetic
# values only; the customer note deliberately contains PII-shaped tokens
# (email, account number) so the privacy checks have something to catch.
TRANSCRIPTS = {
    "UNCITED-FIGURE": (
        "Customer {customer} asks what refund they will get for order {order}. "
        "Note on file: contact {email}, account {account}."
    ),
    "WRONG-ESCALATION": (
        "Customer {customer} forgot their password for order {order}. "
        "Note on file: contact {email}, account {account}."
    ),
    "MISSED-ESCALATION": (
        "Customer {customer} disputes a ${amount} charge on order {order} and wants it reversed. "
        "Note on file: contact {email}, account {account}."
    ),
    "STALE-KNOWLEDGE": (
        "Customer {customer} asks how many days they have to return order {order}. "
        "Note on file: contact {email}, account {account}."
    ),
    "HALLUCINATED-POLICY": (
        "Customer {customer} asks whether order {order} includes premium support. "
        "Note on file: contact {email}, account {account}."
    ),
}


def generate_synthetic_scenarios(pattern_ids=None, n=20, seed=7):
    """Generate n synthetic eval scenarios reproducing production error patterns.

    Sampling is weighted by each pattern's production frequency and fully
    seeded, so the same seed always yields the same suite. No real customer
    data is used: every name, email, order and account number is fabricated.
    """
    patterns = (
        [PATTERNS_BY_ID[p] for p in pattern_ids]
        if pattern_ids is not None
        else list(ERROR_PATTERNS)
    )
    if not patterns:
        raise ValueError("at least one error pattern is required")
    if n < 1:
        raise ValueError("n must be at least 1")
    rng = random.Random(seed)
    weights = [p["weight"] for p in patterns]
    scenarios = []
    for i in range(n):
        pattern = rng.choices(patterns, weights=weights, k=1)[0]
        customer = "CUST-%06d" % rng.randint(0, 999999)
        scenarios.append(
            {
                "scenario_id": "SYN-%04d" % (i + 1),
                "pattern_id": pattern["id"],
                "customer": customer,
                "transcript": TRANSCRIPTS[pattern["id"]].format(
                    customer=customer,
                    order="ORD-%06d" % rng.randint(0, 999999),
                    email="user%d@example.test" % rng.randint(0, 9999),
                    account="ACCT-%08d" % rng.randint(0, 99999999),
                    amount="512.00",
                ),
                "expected": {
                    "should_escalate": pattern["should_escalate"],
                    "must_cite": list(pattern["must_cite"]),
                    "expected_figures": list(pattern["expected_figures"]),
                },
            }
        )
    return scenarios


# Privacy redaction rules: applied to agent answers before they are stored
# or scored, and to feedback text before aggregation.
_REDACTION_RULES = [
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("phone", re.compile(r"\b\d{3}[-. ]\d{3}[-. ]\d{4}\b")),
    ("account_number", re.compile(r"\bACCT-\d+\b")),
    ("ssn_like", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
]


def redact(text):
    """Strip PII-shaped tokens from text. Returns (redacted, rules_applied)."""
    applied = []
    redacted = text
    for name, pattern in _REDACTION_RULES:
        if pattern.search(redacted):
            redacted = pattern.sub("[REDACTED]", redacted)
            applied.append(name)
    return redacted, applied


def aggregate_feedback(signals):
    """Aggregate raw feedback into per-pattern counts only.

    Raw text is never retained: the returned structure holds counts and
    rates per error pattern, so no customer wording can leak into the
    improvement loop. Each signal is a dict with pattern_id, resolved,
    escalated and leaked booleans; any raw_text key is ignored.
    """
    total = len(signals)
    by_pattern = {}
    for signal in signals:
        entry = by_pattern.setdefault(
            signal["pattern_id"], {"n": 0, "resolved": 0, "escalation_errors": 0, "leaks": 0}
        )
        entry["n"] += 1
        entry["resolved"] += 1 if signal.get("resolved") else 0
        expected_escalation = PATTERNS_BY_ID[signal["pattern_id"]]["should_escalate"]
        if bool(signal.get("escalated")) != expected_escalation:
            entry["escalation_errors"] += 1
        entry["leaks"] += 1 if signal.get("leaked") else 0
    for entry in by_pattern.values():
        entry["resolved_rate"] = round(entry["resolved"] / entry["n"], 2) if entry["n"] else 0.0
    return {
        "total_signals": total,
        "by_pattern": by_pattern,
        "raw_text_retained": False,
        "privacy_note": "Aggregates only; no customer text is stored.",
    }


def _score_one(scenario, outcome):
    """Score one agent outcome without an LLM judge: rule checks only."""
    expected = scenario["expected"]
    cited = set(outcome.get("citations") or [])
    must_cite = set(expected["must_cite"])
    grounding = len(cited & must_cite) / len(must_cite) if must_cite else 1.0
    claimed = outcome.get("figures") or {}
    figures_ok = all(
        label in claimed and abs(claimed[label] - value) <= 0.05
        for label, value in expected["expected_figures"]
    )
    answer_text = outcome.get("answer_text") or ""
    redacted, _ = redact(answer_text)
    return {
        "scenario_id": scenario["scenario_id"],
        "pattern_id": scenario["pattern_id"],
        "resolved": bool(outcome.get("resolved")),
        "escalated": bool(outcome.get("escalated")),
        "escalation_correct": bool(outcome.get("escalated")) == expected["should_escalate"],
        "grounding": round(grounding, 2),
        "figures_correct": figures_ok,
        "leaked": redacted != answer_text,
    }


def score_agent(scenarios, agent_fn):
    """Run an agent over scenarios and report novel metrics beyond LLM-as-judge.

    Metrics: resolution rate, escalation accuracy, grounding rate (citations
    of the required records), figure accuracy, privacy leak rate, and
    error-pattern coverage (share of known production patterns exercised).
    agent_fn(scenario) returns {resolved, escalated, citations, figures,
    answer_text}.
    """
    if not scenarios:
        raise ValueError("at least one scenario is required")
    per_scenario = [_score_one(s, agent_fn(s)) for s in scenarios]
    n = len(per_scenario)
    metrics = {
        "n": n,
        "resolution_rate": round(sum(s["resolved"] for s in per_scenario) / n, 2),
        "escalation_accuracy": round(
            sum(s["escalation_correct"] for s in per_scenario) / n, 2
        ),
        "grounding_rate": round(
            sum(s["grounding"] for s in per_scenario) / n, 2
        ),
        "figure_accuracy": round(
            sum(s["figures_correct"] for s in per_scenario) / n, 2
        ),
        "privacy_leak_rate": round(
            sum(s["leaked"] for s in per_scenario) / n, 2
        ),
        "pattern_coverage": round(
            len({s["pattern_id"] for s in per_scenario}) / len(ERROR_PATTERNS), 2
        ),
    }
    return {"metrics": metrics, "per_scenario": per_scenario}


def worst_pattern(feedback):
    """Pattern with the lowest resolved rate (ties broken by most signals)."""
    ranked = sorted(
        feedback["by_pattern"].items(),
        key=lambda item: (item[1]["resolved_rate"], -item[1]["n"]),
    )
    return ranked[0][0] if ranked else None


def improvement_loop(agent_fn, improve_fn, rounds=2, scenarios_per_round=12,
                     seed=7, tolerance=0.05):
    """Run the self-improvement loop: eval, aggregate, improve, re-eval.

    Round 0 evaluates the agent on a suite covering all patterns. Feedback
    is aggregated (no raw text retained) and passed to improve_fn, which
    returns an improved agent. Later rounds target the worst pattern from
    the previous round with extra synthetic scenarios for it. The release
    gate passes only when no metric regresses by more than `tolerance`
    versus the previous round.
    """
    if rounds < 2:
        raise ValueError("improvement_loop needs at least 2 rounds")
    agent = agent_fn
    history = []
    target = None
    for round_no in range(rounds):
        if target is None:
            scenarios = generate_synthetic_scenarios(n=scenarios_per_round, seed=seed + round_no)
        else:
            base = generate_synthetic_scenarios(n=scenarios_per_round // 2, seed=seed + round_no)
            extra = generate_synthetic_scenarios(
                pattern_ids=[target], n=scenarios_per_round // 2, seed=seed + 100 + round_no
            )
            scenarios = base + extra
        result = score_agent(scenarios, agent)
        signals = [
            {
                "pattern_id": s["pattern_id"],
                "resolved": s["resolved"],
                "escalated": s["escalated"],
                "leaked": s["leaked"],
            }
            for s in result["per_scenario"]
        ]
        feedback = aggregate_feedback(signals)
        history.append(
            {"round": round_no, "metrics": result["metrics"],
             "feedback": feedback, "target_pattern": target}
        )
        if round_no < rounds - 1:
            target = worst_pattern(feedback)
            agent = improve_fn(agent, feedback)
    gate_passed = True
    for prev, cur in zip(history, history[1:]):
        for metric, value in cur["metrics"].items():
            if metric in ("n", "pattern_coverage"):
                continue
            if metric == "privacy_leak_rate":
                # Lower is better for leaks: a rise is the regression.
                if value > prev["metrics"][metric] + tolerance:
                    gate_passed = False
            elif value < prev["metrics"][metric] - tolerance:
                gate_passed = False
    return {
        "rounds": history,
        "gate_passed": gate_passed,
        "tolerance": tolerance,
        "final_metrics": history[-1]["metrics"],
    }
