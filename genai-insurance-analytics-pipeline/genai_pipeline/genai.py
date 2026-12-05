"""GenAI explanation layer (deterministic stand-in, no live LLM).

A real deployment calls a hosted LLM behind this same interface; here
the generator is a seeded, template-based stand-in so every run is
reproducible offline and no API key is needed. Every generated
explanation is groundedness-checked before it is published: each
number it cites must appear in the source facts for that claim, and
any number with no source match is flagged as a hallucination.
"""

import re

NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")


def claim_facts(claim):
    """Source facts for one claim row, as plain values."""
    return {
        "claim_id": claim["claim_id"],
        "policy_id": claim["policy_id"],
        "product": claim["product"],
        "diagnosis_group": claim["diagnosis_group"],
        "amount": claim["amount"],
        "duration_days": claim["duration_days"],
        "status": claim["status"],
        "premium_collected": claim["premium_collected"],
    }


def generate_explanation(claim):
    """Deterministic plain-language explanation of a claim outcome."""
    facts = claim_facts(claim)
    return (
        f"Claim {facts['claim_id']} on policy {facts['policy_id']} "
        f"({facts['product']}, {facts['diagnosis_group']}) was "
        f"{facts['status']} for ${facts['amount']:.2f} after "
        f"{facts['duration_days']} days. Premium collected on the "
        f"policy totals ${facts['premium_collected']:.2f}."
    )


def groundedness_check(text, facts):
    """Every number in the text must appear in the source facts.

    Returns the cited numbers, the ones with no source match, and a
    pass/fail verdict.
    """
    source_numbers = set()
    for value in facts.values():
        if isinstance(value, (int, float)):
            source_numbers.add(f"{value:.2f}")
            source_numbers.add(str(value))
        for token in NUMBER_RE.findall(str(value)):
            source_numbers.add(token)
    cited = NUMBER_RE.findall(text)
    unsupported = [n for n in cited if n not in source_numbers]
    return {"cited_numbers": cited,
            "unsupported_numbers": unsupported,
            "grounded": not unsupported}


def summarize_claims(claims):
    """Generate + validate explanations for a list of claim rows."""
    results = []
    for claim in claims:
        facts = claim_facts(claim)
        text = generate_explanation(claim)
        check = groundedness_check(text, facts)
        results.append({"claim_id": claim["claim_id"],
                        "explanation": text,
                        "grounded": check["grounded"],
                        "unsupported_numbers": check["unsupported_numbers"]})
    return results
