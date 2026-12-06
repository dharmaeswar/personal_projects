import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from prompt_lab.seed import seed_data, call_facts
from prompt_lab.standin import VARIANTS, CONTEXTS, generate, evaluate
from prompt_lab.experiments import run_experiments, change_gate, bootstrap_ci


def _sample():
    products, hcps, calls = seed_data()
    hcp = next(h for h in hcps if h["hcp_id"] == calls[0]["hcp_id"])
    product = next(p for p in products if p["product_id"] == calls[0]["product_id"])
    facts = call_facts(calls[0], hcp, product)
    return facts, product, hcp


def test_baseline_hallucinates_and_fails_groundedness():
    facts, product, hcp = _sample()
    summary = generate("baseline", "none", facts, product, hcp)
    assert "87%" in summary
    ev = evaluate(summary, facts, product, hcp)
    assert ev["grounded"] is False


def test_structured_and_fewshot_are_grounded():
    facts, product, hcp = _sample()
    for variant in ("structured", "few-shot", "chain-of-thought"):
        summary = generate(variant, "full", facts, product, hcp)
        ev = evaluate(summary, facts, product, hcp)
        assert ev["grounded"] is True, (variant, summary)
        assert ev["coverage"] == 1.0


def test_all_variant_context_cells_run():
    products, hcps, calls = seed_data()
    results, per_call = run_experiments(calls, hcps, products)
    assert len(results) == len(VARIANTS) * len(CONTEXTS) == 12
    for res in results.values():
        assert res["n"] == 240
        assert 0.0 <= res["mean_score"] <= 1.0
        assert 0.0 <= res["grounded_rate"] <= 1.0
    assert results[("baseline", "none")]["grounded_rate"] == 0.0
    assert results[("structured", "full")]["grounded_rate"] == 1.0


def test_change_gate_picks_grounded_winner_with_ci():
    products, hcps, calls = seed_data()
    results, per_call = run_experiments(calls, hcps, products)
    gate = change_gate(results, per_call)
    assert gate["winner"] != ("baseline", "none")
    assert gate["gate_pass"] is True
    lo, hi = gate["ci"]
    assert lo > 0  # the winner beats the baseline across the whole CI
    assert gate["mean_gain"] >= 0.05


def test_bootstrap_ci_covers_true_mean():
    diffs = [0.2] * 50 + [0.1] * 50
    lo, hi = bootstrap_ci(diffs, seed=7)
    assert lo <= 0.15 <= hi
    assert lo > 0
