import numpy as np

from finetune.model import LogisticModel


def test_predict_shapes_and_range():
    m = LogisticModel(6, seed=0)
    X = np.random.default_rng(0).normal(size=(20, 6))
    p = m.predict_proba(X)
    assert p.shape == (20,)
    assert ((p >= 0) & (p <= 1)).all()
    assert set(np.unique(m.predict(X))) <= {0, 1}


def test_loss_decreases_with_training():
    from finetune.data import generate_episodes

    X, y, _, _ = generate_episodes(100, seed=0, task="target")
    m = LogisticModel(6, seed=0)
    before = m.loss(X, y)
    for _ in range(60):
        m.gradient_step(X, y, lr=0.3)
    assert m.loss(X, y) < before


def test_checkpoint_round_trip(tmp_path):
    m = LogisticModel(6, seed=1)
    path = tmp_path / "ckpt.json"
    m.save_checkpoint(str(path))
    m2 = LogisticModel.load_checkpoint(str(path))
    assert np.allclose(m.weights, m2.weights)
    assert m.bias == m2.bias
