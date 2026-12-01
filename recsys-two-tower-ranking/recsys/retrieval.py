"""Two-tower retrieval model implemented in NumPy.

Honest note: PyTorch is not installed in this environment, so the model
is implemented with NumPy. Every operation names the PyTorch op it
mirrors:

* embedding lookup ........... ``torch.nn.Embedding`` (row indexing)
* dot-product scoring ........ ``torch.matmul`` / ``F.cosine``-style score
* sampled-softmax loss ..... ``torch.nn.CrossEntropyLoss`` on the score
  matrix (row-wise softmax over in-batch items)
* Adam updates ............... ``torch.optim.Adam`` (manual moments below)

Model: a user tower and an item tower each map an id to a dense vector.
Score(user, item) = user_vec . item_vec. Training uses *in-batch
negatives* with a sampled-softmax objective: for a batch of (user,
positive item) pairs, every other item in the batch is treated as a
negative for that user, and the loss is the cross-entropy of the
row-wise softmax over the batch (``torch.nn.CrossEntropyLoss`` on the
score matrix). This is the standard in-batch-negative trick used in
production two-tower retrieval (e.g. DPR-style models): it forces the
positive item to rank *above* the negatives, which is exactly what
top-K retrieval needs. A plain per-entry BCE was tried first and
rejected: with 255 negatives per positive it lets every score drift
very negative, which destroys top-10 ordering even while the loss
looks small.
"""

from __future__ import annotations

import numpy as np


class TwoTowerModel:
    """User tower + item tower with dot-product scoring."""

    def __init__(self, n_users: int, n_items: int, dim: int = 32,
                 seed: int = 42):
        rng = np.random.default_rng(seed)
        scale = 1.0 / np.sqrt(dim)
        self.user_emb = rng.normal(0, scale, size=(n_users, dim))
        self.item_emb = rng.normal(0, scale, size=(n_items, dim))
        self.dim = dim
        self.n_users = n_users
        self.n_items = n_items
        # Adam state (torch.optim.Adam moments), one per parameter matrix.
        self._m_u = np.zeros_like(self.user_emb)
        self._v_u = np.zeros_like(self.user_emb)
        self._m_i = np.zeros_like(self.item_emb)
        self._v_i = np.zeros_like(self.item_emb)
        self._step = 0

    def score(self, user_ids: np.ndarray, item_ids: np.ndarray) -> np.ndarray:
        """Dot-product score for explicit (user, item) pairs."""
        return np.sum(self.user_emb[user_ids] * self.item_emb[item_ids],
                      axis=1)

    def score_all_items(self, user_id: int) -> np.ndarray:
        """Score every item for one user (candidate generation)."""
        return self.item_emb @ self.user_emb[user_id]

    def retrieve(self, user_id: int, k: int = 50) -> np.ndarray:
        """Top-``k`` item ids for ``user_id`` by dot-product score."""
        scores = self.score_all_items(user_id)
        k = min(k, len(scores))
        return np.argsort(-scores)[:k]

    def _adam_step(self, grad_u: np.ndarray, grad_i: np.ndarray,
                   lr: float = 0.01, beta1: float = 0.9, beta2: float = 0.999,
                   eps: float = 1e-8) -> None:
        """One Adam update (mirrors torch.optim.Adam defaults)."""
        self._step += 1
        for m, v, g, p in ((self._m_u, self._v_u, grad_u, self.user_emb),
                          (self._m_i, self._v_i, grad_i, self.item_emb)):
            m[:] = beta1 * m + (1 - beta1) * g
            v[:] = beta2 * v + (1 - beta2) * (g * g)
            m_hat = m / (1 - beta1 ** self._step)
            v_hat = v / (1 - beta2 ** self._step)
            p -= lr * m_hat / (np.sqrt(v_hat) + eps)

    def train_batch(self, user_ids: np.ndarray, item_ids: np.ndarray,
                    lr: float = 0.05) -> float:
        """One in-batch-negative sampled-softmax step; returns batch loss.

        Scores ``S = U_batch @ V_batch.T`` (batch x batch). The target for
        row i is column i (the positive item). Loss is the row-wise
        softmax cross-entropy, i.e. ``CrossEntropyLoss(S, arange(b))``.
        Gradient: ``(softmax(S) - I) / b``.
        """
        user_ids = np.asarray(user_ids)
        item_ids = np.asarray(item_ids)
        b = len(user_ids)
        U = self.user_emb[user_ids]          # (b, dim) -- Embedding lookup
        V = self.item_emb[item_ids]          # (b, dim)
        logits = U @ V.T                     # (b, b) -- matmul scoring
        shifted = logits - logits.max(axis=1, keepdims=True)
        exp = np.exp(shifted)
        probs = exp / exp.sum(axis=1, keepdims=True)
        loss = float(-np.mean(np.log(probs[np.arange(b), np.arange(b)]
                                     + 1e-12)))

        # dL/dlogits for mean row-wise CE: (softmax - one_hot) / b
        d_logits = (probs - np.eye(b)) / b
        dU = d_logits @ V
        dV = d_logits.T @ U
        # Accumulate gradients per id (rows may repeat within a batch).
        grad_u = np.zeros_like(self.user_emb)
        grad_i = np.zeros_like(self.item_emb)
        np.add.at(grad_u, user_ids, dU)
        np.add.at(grad_i, item_ids, dV)
        self._adam_step(grad_u, grad_i, lr=lr)
        return float(loss)

    def fit(self, user_ids: np.ndarray, item_ids: np.ndarray,
            epochs: int = 10, batch_size: int = 256, lr: float = 0.05,
            seed: int = 42, verbose: bool = False) -> list[float]:
        """Train on clicked (user, item) pairs; returns per-epoch loss."""
        rng = np.random.default_rng(seed)
        user_ids = np.asarray(user_ids)
        item_ids = np.asarray(item_ids)
        n = len(user_ids)
        history: list[float] = []
        for epoch in range(epochs):
            perm = rng.permutation(n)
            losses = []
            for start in range(0, n, batch_size):
                idx = perm[start:start + batch_size]
                losses.append(self.train_batch(user_ids[idx], item_ids[idx],
                                               lr=lr))
            epoch_loss = float(np.mean(losses))
            history.append(epoch_loss)
            if verbose:
                print(f"epoch {epoch + 1}/{epochs}  loss={epoch_loss:.4f}")
        return history
