"""LLM-assisted analytical workflows for multi-asset analytics.

Models the BXMA AI & Quantitative Analytics work: turning an open-ended
investment question into a governed analytical workstream, drafting the
prompt an LLM would receive, and checking the LLM's answer against the
computed KPIs before anything is published.

No live model is called here. The ``summarize_offline`` function is a
deterministic template stand-in for the model call, so the pipeline runs
end to end without API keys — and the same validation that guards the
template output guards a real model answer. Every number an LLM writes
must match a computed KPI (within 0.01); anything else is flagged as
unverified instead of being published.

Governance rules enforced in code:
- prompts carry a version and the ground-truth KPI facts, so the model
  is told to use only supplied numbers;
- every workflow run returns an audit record (prompt version, model,
  workstream, validation outcome);
- a summary that fails validation is never marked publishable.
"""

from __future__ import annotations

import re

PROMPT_VERSION = "llm-workflows-v1"
OFFLINE_MODEL = "offline-template-v1"

# Keyword -> (workstream id, label, required KPI inputs).
WORKSTREAMS = {
    "health": (
        "product-health",
        "Product health check",
        ("health_score", "health_band", "excess_3y", "flow_rate_pct"),
    ),
    "peer": (
        "peer-positioning",
        "Competitive peer positioning",
        ("excess_3y", "expense_ratio_pct"),
    ),
    "flow": (
        "flow-analysis",
        "Net-flow analysis",
        ("net_flow_usd_m", "flow_rate_pct", "aum_usd_m"),
    ),
    "risk": (
        "risk-review",
        "Risk-adjusted return review",
        ("sharpe_like", "excess_3y", "health_score"),
    ),
    "report": (
        "executive-reporting",
        "Executive reporting summary",
        ("health_score", "health_band", "excess_3y", "flow_rate_pct"),
    ),
}

_KEYWORDS = {
    "health": ("health", "healthy", "score", "watch", "at risk", "flag"),
    "peer": ("peer", "quartile", "competitor", "rank", "position"),
    "flow": ("flow", "inflow", "outflow", "redemption", "subscription"),
    "risk": ("risk", "sharpe", "volatility", "drawdown", "stress"),
    "report": ("report", "summary", "executive", "board", "dashboard"),
}


def translate_question(question):
    """Turn an open-ended question into a governed analytical workstream.

    Returns a dict with the workstream id, label, matched keywords and
    the KPI inputs the workstream needs. Unknown questions map to the
    general workstream instead of being silently dropped.
    """
    text = (question or "").lower()
    matched = []
    for key, words in _KEYWORDS.items():
        hits = [w for w in words if w in text]
        if hits:
            matched.append((key, hits))
    if not matched:
        return {
            "workstream": "general",
            "label": "General analytical review",
            "matched_keywords": [],
            "required_inputs": ("health_score", "health_band", "excess_3y"),
        }
    # Most keyword hits wins; ties break by first workstream listed.
    key, hits = max(matched, key=lambda item: len(item[1]))
    workstream, label, inputs = WORKSTREAMS[key]
    return {
        "workstream": workstream,
        "label": label,
        "matched_keywords": sorted(hits),
        "required_inputs": inputs,
    }


def build_prompt(workstream, strategy, kpis):
    """Build the governed prompt an LLM would receive for a workstream.

    The computed KPI facts are embedded as ground truth, with an
    explicit rule to use only those numbers and to say "not in the
    data" for anything else. The prompt carries its version so a
    later audit can tell exactly which template produced an answer.
    """
    facts = "\n".join(
        f"- {name}: {kpis[name]}" for name in workstream["required_inputs"]
    )
    return (
        f"[prompt {PROMPT_VERSION} | workstream: {workstream['workstream']}]\n"
        f"Strategy: {strategy['name']} ({strategy['asset_class']})\n"
        "Ground-truth facts — use ONLY these numbers. If a fact is not\n"
        "listed here, write \"not in the data\" instead of guessing.\n"
        f"{facts}\n"
        f"Task: {workstream['label']} for this strategy in one short\n"
        "paragraph, then one plain-language recommendation."
    )


_NUMBER_RE = re.compile(r"-?\d+(?:\.\d+)?")


def extract_numbers(text):
    """All numbers appearing in a piece of text, as floats."""
    return [float(m) for m in _NUMBER_RE.findall(text or "")]


def validate_summary(text, kpis, allowed_extra=()):
    """Check every number in a summary against the computed KPIs.

    Returns {"ok": bool, "checked": int, "unmatched": [...]}. A number
    counts as verified when it matches a KPI value (or an explicitly
    allowed extra, e.g. a year) within 0.01. Unmatched numbers are
    reported, never silently accepted.
    """
    known = [float(v) for v in kpis.values() if isinstance(v, (int, float))]
    known.extend(float(v) for v in allowed_extra)
    unmatched = []
    for number in extract_numbers(text):
        if not any(abs(number - value) <= 0.01 for value in known):
            unmatched.append(number)
    return {
        "ok": not unmatched,
        "checked": len(extract_numbers(text)),
        "unmatched": unmatched,
    }


def summarize_offline(strategy, kpis):
    """Deterministic template summary — the offline stand-in for an LLM.

    Uses only computed KPI values, so its numbers always validate.
    A real model answer would go through the same validate_summary
    check before publication.
    """
    return (
        f"{strategy['name']} scores {kpis['health_score']} "
        f"({kpis['health_band']}), with three-year excess return "
        f"{kpis['excess_3y']} percentage points and a net-flow rate of "
        f"{kpis['flow_rate_pct']} percent of AUM. "
        f"Recommendation: {'monitor closely' if kpis['health_band'] != 'Strong' else 'hold and review at the next quarterly check'}."
    )


def governance_record(prompt, model, workstream, validation):
    """Audit entry for one LLM workflow run."""
    return {
        "prompt_version": PROMPT_VERSION,
        "model": model,
        "workstream": workstream["workstream"],
        "validation_ok": validation["ok"],
        "numbers_checked": validation["checked"],
        "unmatched_numbers": validation["unmatched"],
        "publishable": validation["ok"],
    }


def run_llm_workflow(question, strategy, kpis, model=OFFLINE_MODEL):
    """End-to-end governed workflow: question -> prompt -> answer -> check.

    Returns the workstream, prompt, summary, validation result and
    audit record. The summary is publishable only when validation
    passes; a failed check is reported, never hidden.
    """
    workstream = translate_question(question)
    prompt = build_prompt(workstream, strategy, kpis)
    summary = summarize_offline(strategy, kpis)
    # Numbers inside the strategy name itself (e.g. "60/40") are
    # verified against the name, not against the KPIs.
    validation = validate_summary(summary, kpis,
                                  allowed_extra=extract_numbers(strategy["name"]))
    return {
        "workstream": workstream,
        "prompt": prompt,
        "summary": summary,
        "validation": validation,
        "audit": governance_record(prompt, model, workstream, validation),
    }
