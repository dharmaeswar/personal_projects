from ml_platform.job_matching import (JobMatchModel, auc, evaluate,
    generate_pairs, run_job_matching, score_psi, tokenize, tune_threshold)

def test_tokenize_drops_stopwords():
    assert tokenize("Python and SQL for pipelines") == ["python", "sql", "pipelines"]

def test_pairs_deterministic_and_labeled():
    a, b = generate_pairs(50, 7), generate_pairs(50, 7)
    assert a == b and all(p["label"] in (0, 1) for p in a)

def test_model_learns_overlap_signal():
    pairs = generate_pairs(400, 42)
    model = JobMatchModel().fit(pairs[:300])
    assert evaluate(model, pairs[300:])["auc"] > 0.75

def test_rank_puts_matching_resume_first():
    model = JobMatchModel().fit(generate_pairs(300, 42))
    ranked = model.rank("python sql statistics", ["java tableau", "python sql statistics"])
    assert ranked[0][1] == "python sql statistics" and ranked[0][0] > ranked[1][0]

def test_auc_perfect_and_random():
    assert auc([0.9, 0.1], [1, 0]) == 1.0
    assert auc([0.5, 0.5], [1, 0]) == 0.5

def test_threshold_tuning_in_range():
    pairs = generate_pairs(300, 42)
    model = JobMatchModel().fit(pairs)
    assert 0 < tune_threshold(model, pairs) < 1

def test_psi_zero_for_identical_and_positive_for_shift():
    vals = [0.1, 0.3, 0.5, 0.7, 0.9] * 4
    assert abs(score_psi(vals, vals)) < 1e-9
    assert score_psi(vals, [0.95] * 20) > 0.1

def test_end_to_end_run():
    out = run_job_matching()
    assert out["metrics"]["auc"] > 0.75 and out["score_psi"] >= 0
