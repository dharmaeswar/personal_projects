"""Message-passing graph neural network, written from scratch in NumPy.

Architecture: two rounds of neighbour message passing over the molecular
graph, mean readout to a graph embedding, then a two-layer MLP head with
a sigmoid output for the potent / not-potent label. No deep-learning
framework is used; gradients are analytic (see _backward) and are checked
against numerical gradients in the test suite.

This is a teaching-scale model: it shows the training loop, the
evaluation and the agentic workflow around it. It is not a claim of a
production molecular model, and it does not use PyTorch, JAX or RDKit.
"""

import numpy as np

from .features import adjacency, atom_features


def _sigmoid(z):
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30.0, 30.0)))


def _relu(z):
    return np.maximum(0.0, z)


class GNN:
    """Two-round message-passing network for binary molecular labels."""

    def __init__(self, in_dim=7, hidden=16, head=8, seed=0):
        rng = np.random.default_rng(seed)
        scale1 = np.sqrt(2.0 / in_dim)
        scale2 = np.sqrt(2.0 / hidden)
        scale3 = np.sqrt(2.0 / hidden)
        self.params = {
            "W1": rng.normal(0, scale1, (in_dim, hidden)),
            "b1": np.zeros(hidden),
            "W2": rng.normal(0, scale2, (hidden, hidden)),
            "b2": np.zeros(hidden),
            "Wh": rng.normal(0, scale3, (hidden, head)),
            "bh": np.zeros(head),
            "wo": rng.normal(0, np.sqrt(2.0 / head), head),
            "bo": np.zeros(1),
        }

    def forward(self, mol):
        """Return (probability, cache) for one molecule."""
        x = atom_features(mol)
        a = adjacency(mol)
        p = self.params
        u1 = a @ x @ p["W1"] + p["b1"]
        h1 = _relu(u1)
        u2 = a @ h1 @ p["W2"] + p["b2"]
        h2 = _relu(u2)
        z = h2.mean(axis=0)
        uh = z @ p["Wh"] + p["bh"]
        hh = _relu(uh)
        logit = float(hh @ p["wo"] + p["bo"][0])
        cache = {"x": x, "a": a, "u1": u1, "h1": h1, "u2": u2, "h2": h2,
                 "z": z, "uh": uh, "hh": hh, "logit": logit}
        return _sigmoid(logit), cache

    def _backward(self, mol, y, cache):
        """Analytic gradients of the BCE loss for one molecule."""
        p = self.params
        prob = _sigmoid(cache["logit"])
        dlogit = prob - y
        grads = {}
        grads["wo"] = cache["hh"] * dlogit
        grads["bo"] = np.array([dlogit])
        dhh = p["wo"] * dlogit
        duh = dhh * (cache["uh"] > 0)
        grads["Wh"] = np.outer(cache["z"], duh)
        grads["bh"] = duh
        dz = duh @ p["Wh"].T
        n = len(mol)
        dh2 = np.repeat((dz / n)[None, :], n, axis=0)
        du2 = dh2 * (cache["u2"] > 0)
        grads["W2"] = (cache["a"] @ cache["h1"]).T @ du2
        grads["b2"] = du2.sum(axis=0)
        dh1 = cache["a"].T @ (du2 @ p["W2"].T)
        du1 = dh1 * (cache["u1"] > 0)
        grads["W1"] = (cache["a"] @ cache["x"]).T @ du1
        grads["b1"] = du1.sum(axis=0)
        return grads

    def loss_and_grads(self, rows):
        """Mean BCE loss and mean gradients over a list of rows."""
        total_loss = 0.0
        grads = {k: np.zeros_like(v) for k, v in self.params.items()}
        for row in rows:
            prob, cache = self.forward(row["mol"])
            y = row["label"]
            eps = 1e-12
            total_loss += -(y * np.log(prob + eps) + (1 - y) * np.log(1 - prob + eps))
            g = self._backward(row["mol"], y, cache)
            for k in grads:
                grads[k] += g[k]
        n = max(len(rows), 1)
        return total_loss / n, {k: v / n for k, v in grads.items()}

    def predict(self, mol):
        prob, _cache = self.forward(mol)
        return float(prob)


def train(rows, val_rows=None, hidden=12, head=8, seed=0, epochs=250,
          lr=0.02, l2=5e-3):
    """Train a GNN with Adam; return (model, history dict)."""
    model = GNN(hidden=hidden, head=head, seed=seed)
    m = {k: np.zeros_like(v) for k, v in model.params.items()}
    v = {k: np.zeros_like(v) for k, v in model.params.items()}
    history = {"train_loss": [], "val_loss": []}
    beta1, beta2, eps = 0.9, 0.999, 1e-8
    for step in range(1, epochs + 1):
        loss, grads = model.loss_and_grads(rows)
        for k in model.params:
            grads[k] = grads[k] + l2 * model.params[k]
            m[k] = beta1 * m[k] + (1 - beta1) * grads[k]
            v[k] = beta2 * v[k] + (1 - beta2) * (grads[k] ** 2)
            m_hat = m[k] / (1 - beta1 ** step)
            v_hat = v[k] / (1 - beta2 ** step)
            model.params[k] -= lr * m_hat / (np.sqrt(v_hat) + eps)
        history["train_loss"].append(loss)
        if val_rows:
            val_loss, _g = model.loss_and_grads(val_rows)
            history["val_loss"].append(val_loss)
    return model, history


class DescriptorBaseline:
    """Logistic regression on the six descriptors, for comparison."""

    def __init__(self, seed=0):
        rng = np.random.default_rng(seed)
        self.w = rng.normal(0, 0.1, 6)
        self.b = 0.0

    def fit(self, rows, epochs=500, lr=0.1):
        from .features import descriptor_vector
        x = np.array([descriptor_vector(r["mol"]) for r in rows])
        y = np.array([r["label"] for r in rows], dtype=np.float64)
        for _ in range(epochs):
            p = _sigmoid(x @ self.w + self.b)
            err = p - y
            self.w -= lr * (x.T @ err) / len(rows)
            self.b -= lr * err.mean()
        return self

    def predict(self, mol):
        from .features import descriptor_vector
        return float(_sigmoid(descriptor_vector(mol) @ self.w + self.b))
