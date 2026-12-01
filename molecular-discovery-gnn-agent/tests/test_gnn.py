import numpy as np

from molgnn.data import load_library, stratified_split
from molgnn.gnn import GNN, DescriptorBaseline, train
from molgnn.smiles import parse_smiles


def test_forward_probability_range():
    model = GNN(seed=0)
    for smiles in ("CCO", "c1ccccc1", "CC(=O)Nc1ccccc1"):
        prob = model.predict(parse_smiles(smiles))
        assert 0.0 < prob < 1.0


def test_forward_deterministic():
    model = GNN(seed=3)
    mol = parse_smiles("CC(=O)Nc1ccccc1")
    assert model.predict(mol) == model.predict(mol)


def test_gradients_match_numerical():
    """Analytic backprop checked against central finite differences."""
    rows = [{"mol": parse_smiles("CCO"), "label": 1}]
    model = GNN(hidden=4, head=4, seed=0)
    loss, grads = model.loss_and_grads(rows)
    eps = 1e-5
    for key, (i, j) in [("W1", (0, 0)), ("W2", (0, 0)), ("Wh", (0, 0))]:
        orig = model.params[key][i, j]
        model.params[key][i, j] = orig + eps
        plus, _ = model.loss_and_grads(rows)
        model.params[key][i, j] = orig - eps
        minus, _ = model.loss_and_grads(rows)
        model.params[key][i, j] = orig
        numeric = (plus - minus) / (2 * eps)
        assert abs(numeric - grads[key][i, j]) < 1e-4, (key, numeric, grads[key][i, j])
    for key in ("wo",):
        orig = model.params[key][0]
        model.params[key][0] = orig + eps
        plus, _ = model.loss_and_grads(rows)
        model.params[key][0] = orig - eps
        minus, _ = model.loss_and_grads(rows)
        model.params[key][0] = orig
        numeric = (plus - minus) / (2 * eps)
        assert abs(numeric - grads[key][0]) < 1e-4


def test_training_loss_decreases():
    rows = load_library()
    splits = stratified_split(rows)
    model, history = train(splits["train"], splits["val"], seed=0, epochs=300)
    assert history["train_loss"][-1] < history["train_loss"][0]
    assert history["train_loss"][-1] < 0.6


def test_trained_model_beats_chance_on_test():
    rows = load_library()
    splits = stratified_split(rows)
    model, _h = train(splits["train"], splits["val"], seed=0, epochs=300)
    from molgnn.evaluate import evaluate
    metrics = evaluate(splits["test"], model.predict)
    assert metrics["accuracy"] >= 0.6


def test_baseline_trains_and_predicts():
    rows = load_library()
    splits = stratified_split(rows)
    baseline = DescriptorBaseline(seed=0).fit(splits["train"])
    prob = baseline.predict(parse_smiles("CC(=O)Nc1ccccc1"))
    assert 0.0 <= prob <= 1.0
