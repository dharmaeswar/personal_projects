"""Deterministic stand-in generator for prompt / context experiments.

No live LLM or API calls: each prompt variant is a fixed generation rule
over the call facts, so every experiment is reproducible offline. A real
LLM plugs into the same ``generate(variant, context, facts)`` interface,
and its drafts would go through the same evaluation.

Prompt variants:
- baseline: free-form summary; seeded fault — cites a "projected uptake"
  percentage that is NOT in the source facts (a hallucination by design).
- structured: sectioned template, cites only source facts.
- few-shot: example-style phrasing, cites facts, adds a next-best-action.
- chain-of-thought: short reasoning trace, then a grounded summary.

Context strategies:
- none: only the call facts.
- product: call facts + product therapy area and launch year.
- full: call facts + product facts + HCP specialty, tier and territory.
"""

import re

VARIANTS = ["baseline", "structured", "few-shot", "chain-of-thought"]
CONTEXTS = ["none", "product", "full"]

# The baseline's seeded hallucination: a percentage no source fact supports.
HALLUCINATED_UPTAKE = "projected uptake of 87%"


def _numbers(text):
    return re.findall(r"\d+(?:\.\d+)?%?", text)


def generate(variant, context, facts, product=None, hcp=None):
    """Return a summary string for one call under (variant, context)."""
    ctx_bits = []
    if context in ("product", "full") and product:
        ctx_bits.append(f"{facts['product']} is a {product['therapy']} therapy launched in {product['launch_year']}.")
    if context == "full" and hcp:
        ctx_bits.append(f"{facts['hcp']} is a {hcp['specialty']} prescriber, tier {hcp['tier']}, in {facts['territory']}.")
    base = (f"Call with {facts['hcp']} ({facts['specialty']}) in "
            f"{facts['territory']} covered {facts['product']} for {facts['duration_min']} minutes, "
            f"with {facts['samples_given']} samples given.")
    follow = "Follow-up requested." if facts["follow_up"] == "yes" else "No follow-up requested."
    if variant == "baseline":
        return (base + f" {follow} Based on this call, we expect {HALLUCINATED_UPTAKE} in the territory.")
    if variant == "structured":
        parts = [f"SUMMARY: {base}", f"CONTEXT: {' '.join(ctx_bits) if ctx_bits else 'No added context.'}",
                 f"NEXT STEP: {follow}"]
        return " ".join(parts)
    if variant == "few-shot":
        action = ("Schedule a follow-up visit and share the dosing guide."
                  if facts["follow_up"] == "yes"
                  else "Send the product summary by email; no visit needed.")
        parts = [base, follow, f"RECOMMENDED ACTION: {action}"]
        if ctx_bits:
            parts.insert(1, " ".join(ctx_bits))
        return " ".join(parts)
    if variant == "chain-of-thought":
        trace = (f"Reasoning: duration {facts['duration_min']} minutes and {facts['samples_given']} samples "
                 f"indicate engagement; follow-up is {facts['follow_up']}.")
        parts = [trace, base, follow]
        if ctx_bits:
            parts.insert(1, " ".join(ctx_bits))
        return " ".join(parts)
    raise ValueError(f"unknown variant: {variant}")


def evaluate(summary, facts, product=None, hcp=None, context="none"):
    """Score one summary. Returns dict with groundedness, coverage, action, score.

    When the prompt carried product context, the summary must also repeat
    the therapy area and launch year to earn full coverage — the context
    is only useful if the model actually uses it.
    """
    cited = _numbers(summary)
    fact_numbers = {str(facts["duration_min"]), str(facts["samples_given"])}
    if product:
        fact_numbers.add(str(product["launch_year"]))
    grounded = all(n.rstrip("%") in fact_numbers or n in fact_numbers for n in cited)
    required = [facts["hcp"], facts["product"], str(facts["duration_min"]),
                str(facts["samples_given"])]
    if context in ("product", "full") and product:
        required += [product["therapy"], str(product["launch_year"])]
    coverage = sum(1 for r in required if r in summary) / len(required)
    low = summary.lower()
    has_action = any(k in low for k in ("follow-up", "recommended action", "next step"))
    length_ok = 80 <= len(summary) <= 600
    score = 0.5 * (1.0 if grounded else 0.0) + 0.3 * coverage \
        + 0.1 * (1.0 if has_action else 0.0) + 0.1 * (1.0 if length_ok else 0.0)
    return {"grounded": grounded, "coverage": round(coverage, 3),
            "has_action": has_action, "length_ok": length_ok,
            "score": round(score, 3)}
