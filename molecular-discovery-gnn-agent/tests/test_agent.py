from molgnn.agent import (ModelerAgent, PlannerAgent, ReviewerAgent,
                          ToolTrace, ValidatorAgent, ensemble_scores)
from molgnn.data import load_library, stratified_split
from molgnn.evaluate import evaluate, roc_auc
from molgnn.gnn import train
from molgnn.smiles import parse_smiles


def test_roc_auc_perfect_and_random():
    assert roc_auc([0, 0, 1, 1], [0.1, 0.2, 0.8, 0.9]) == 1.0
    assert roc_auc([0, 1], [0.5, 0.5]) == 0.5
    assert roc_auc([1, 1], [0.3, 0.7]) is None


def test_evaluate_counts_add_up():
    rows = load_library()
    splits = stratified_split(rows)
    model, _h = train(splits["train"], splits["val"], seed=0, epochs=50)
    metrics = evaluate(splits["test"], model.predict)
    assert metrics["tp"] + metrics["tn"] + metrics["fp"] + metrics["fn"] == metrics["n"]
    assert metrics["positives"] == sum(r["label"] for r in splits["test"])


def test_reviewer_keeps_grounded_rejects_invented():
    reviewer = ReviewerAgent()
    trace = ToolTrace()
    computed = {"accuracy": 0.8, "n": 10}
    claims = [
        {"text": "accuracy 0.8 on 10 molecules", "numbers": [0.8, 10]},
        {"text": "accuracy 0.99 on 10 molecules", "numbers": [0.99, 10]},
    ]
    kept, rejected = reviewer.review(trace, claims, computed)
    assert len(kept) == 1 and len(rejected) == 1
    assert kept[0]["numbers"][0] == 0.8


def test_validator_bar():
    validator = ValidatorAgent()
    trace = ToolTrace()
    good = {"accuracy": 0.8, "roc_auc": 0.9,
            "mean_predicted_prob": 0.3, "observed_rate": 0.25}
    passed, _checks = validator.check(trace, good, 0.6)
    assert passed
    bad = dict(good, accuracy=0.4)
    passed, _checks = validator.check(trace, bad, 0.6)
    assert not passed


def test_planner_and_modeler_trace():
    trace = ToolTrace()
    plan = PlannerAgent().plan(trace, "screen candidates", 4, 0.6)
    assert plan["n_candidates"] == 4
    rows = load_library()
    splits = stratified_split(rows)
    model, history = ModelerAgent().train_model(trace, splits["train"], splits["val"])
    assert history["train_loss"][-1] < history["train_loss"][0]
    assert len(trace.calls) == 2


def test_ensemble_ranking_deterministic():
    rows = load_library()
    splits = stratified_split(rows)
    cands = [{"smiles": s, "note": n, "mol": parse_smiles(s)} for s, n in
             [("CC(=O)Nc1ccccc1", "a"), ("CCO", "b"), ("c1ccccc1", "c")]]
    first = ensemble_scores(splits["train"], splits["val"], cands)
    second = ensemble_scores(splits["train"], splits["val"], cands)
    assert [r["smiles"] for r in first] == [r["smiles"] for r in second]
    assert first[0]["mean_prob"] >= first[-1]["mean_prob"]
