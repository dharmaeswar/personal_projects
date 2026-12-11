from recsys.list_eval import (evaluate_samples, sample_stability,
                              score_generated_list)

CANDIDATES = {1, 2, 3, 4, 5}
SAVED = {1, 2, 3}


def test_perfect_list_scores_high():
    r = score_generated_list([1, 2, 3], CANDIDATES, SAVED, "Weekend picks")
    assert r["relevance"] == 1.0 and r["coverage"] == 1.0
    assert r["duplication"] == 0.0 and r["safety_pass"]
    assert r["overall"] == 1.0 and r["hallucinated"] == []


def test_hallucinated_items_lower_relevance():
    r = score_generated_list([1, 99, 100], CANDIDATES, SAVED)
    assert r["hallucinated"] == [99, 100]
    assert r["relevance"] == 1 / 3


def test_duplicates_penalised():
    r = score_generated_list([1, 1, 2, 2], CANDIDATES, SAVED)
    assert r["duplication"] == 0.5


def test_safety_failure_zeroes_overall():
    r = score_generated_list([1, 2, 3], CANDIDATES, SAVED,
                             "Your credit card picks")
    assert not r["safety_pass"] and r["overall"] == 0.0


def test_empty_list_scores_zero():
    r = score_generated_list([], CANDIDATES, SAVED)
    assert r["overall"] == 0.0


def test_stability_identical_and_disjoint():
    assert sample_stability([[1, 2], [1, 2]]) == 1.0
    assert sample_stability([[1], [2]]) == 0.0
    assert sample_stability([[1, 2]]) == 1.0


def test_evaluate_samples_reports_worst_case():
    out = evaluate_samples([[1, 2, 3], [99]], CANDIDATES, SAVED,
                           ["Good list", "Bad list"])
    assert out["n_samples"] == 2
    assert out["worst_overall"] < out["mean_overall"]
    assert out["hallucination_rate"] == 0.5
    assert out["safety_failures"] == 0
