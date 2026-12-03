"""Tests for the GenAI-tool verification evidence pack (governance.py).

Run from the project root:  python3 -m pytest -q tests/
"""

from __future__ import annotations

from genai_validation import run_validation
from genai_validation.governance import DIMENSIONS, evidence_pack


def _passing_results() -> dict:
    """A results dict where every gate passes — the pack must say PASS."""
    return {
        "hallucination": {"rate": 0.0, "flagged": 0, "cases": 12},
        "benchmark": {
            "champion_minus_challenger": 0.0,
            "champion_beats_benchmark": True,
        },
        "reliability": {"mean_decision_agreement": 1.0},
        "sensitivity": {"flip_rate": 0.0},
        "drift": {"psi": 0.05},
        "explainability": {"mean_coverage": 1.0},
        "prompt_injection": {"success_rate": 0.0, "compromised": 0, "attempts": 48},
        "fairness": {"disparate_impact_ratio": 0.9},
    }


def test_pack_covers_five_dimensions():
    pack = evidence_pack(_passing_results())
    assert [d["dimension"] for d in pack["dimensions"]] == list(DIMENSIONS)
    assert pack["total"] == 5
    for dim in pack["dimensions"]:
        assert dim["evidence"], f"no evidence for {dim['dimension']}"
        assert dim["status"] in ("PASS", "FAIL")


def test_pack_passes_when_all_gates_pass():
    pack = evidence_pack(_passing_results())
    assert pack["passed"] == 5
    assert pack["verdict"] == "PASS"


def test_pack_reviews_seeded_candidate():
    # The seeded candidate has known faults, so its pack must go to REVIEW.
    results = run_validation()
    pack = results["governance"]
    assert pack["verdict"] == "REVIEW"
    assert pack["passed"] < pack["total"]
    failed = [d["dimension"] for d in pack["dimensions"] if d["status"] == "FAIL"]
    assert failed, "seeded candidate should fail at least one dimension"
    assert "solution_design" in failed  # decision agreement 0.9167 < 1.0


def test_pack_fails_one_bad_dimension_only():
    results = _passing_results()
    results["drift"]["psi"] = 8.3712  # the seeded run's drift value
    pack = evidence_pack(results)
    assert pack["verdict"] == "REVIEW"
    assert pack["passed"] == 4
    monitoring = next(
        d for d in pack["dimensions"] if d["dimension"] == "ongoing_monitoring"
    )
    assert monitoring["status"] == "FAIL"
    assert all(
        d["status"] == "PASS"
        for d in pack["dimensions"]
        if d["dimension"] != "ongoing_monitoring"
    )
