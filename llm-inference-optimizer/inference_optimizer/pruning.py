"""Magnitude pruning: shrink a model by removing its least useful weights.

Serving a smaller model is cheaper: fewer weights means less memory,
less bandwidth per token, and a faster matmul. Magnitude pruning keeps
the largest-magnitude weights and zeroes the rest, then checks that the
pruned model still behaves like the dense one on sample inputs. If the
output drift is over tolerance, the sparsity is too aggressive and the
prune is rejected — the gate, not optimism, decides.

Everything is plain Python on small synthetic weight lists. No real
model weights anywhere.
"""

import math


def sparsity(values):
    """Fraction of entries that are exactly zero."""
    flat = _flatten(values)
    if not flat:
        raise ValueError("cannot measure sparsity of an empty input")
    return sum(1 for v in flat if v == 0) / len(flat)


def _flatten(values):
    """Flatten a flat list or a list of rows into one list."""
    flat = []
    for v in values:
        if isinstance(v, list):
            flat.extend(v)
        else:
            flat.append(v)
    return flat


def magnitude_prune(weights, target_sparsity):
    """Zero the smallest-magnitude weights to reach ``target_sparsity``.

    Returns (pruned_weights, mask) where mask is 1 for kept weights and
    0 for pruned ones. Exactly ``round(target_sparsity * n)`` weights are
    pruned (ties broken by position, lowest index first), so the achieved
    sparsity is known exactly. The input list is not modified.
    """
    if not 0 <= target_sparsity <= 1:
        raise ValueError("target_sparsity must be between 0 and 1")
    weights = list(weights)
    n = len(weights)
    if n == 0:
        raise ValueError("cannot prune an empty list")
    n_prune = int(round(target_sparsity * n))
    order = sorted(range(n), key=lambda i: (abs(weights[i]), i))
    pruned_idx = set(order[:n_prune])
    pruned = [0.0 if i in pruned_idx else weights[i] for i in range(n)]
    mask = [0 if i in pruned_idx else 1 for i in range(n)]
    return pruned, mask


def structured_prune_rows(matrix, target_sparsity):
    """Drop whole rows (filters/neurons) with the smallest L2 norm.

    Structured pruning removes entire rows, so the surviving matrix is
    still dense and runs at full speed on a regular matmul — unlike
    unstructured pruning, which leaves scattered zeros. Returns
    (pruned_matrix, kept_row_indices).
    """
    if not 0 <= target_sparsity <= 1:
        raise ValueError("target_sparsity must be between 0 and 1")
    if not matrix:
        raise ValueError("cannot prune an empty matrix")
    n_rows = len(matrix)
    n_prune = int(round(target_sparsity * n_rows))
    norms = [(math.sqrt(sum(v * v for v in row)), i)
             for i, row in enumerate(matrix)]
    norms.sort()
    pruned_idx = {i for _, i in norms[:n_prune]}
    kept = [i for i in range(n_rows) if i not in pruned_idx]
    return [list(matrix[i]) for i in kept], kept


def _matvec(matrix, vector):
    """Matrix times vector."""
    if any(len(row) != len(vector) for row in matrix):
        raise ValueError("matrix rows must match the vector length")
    return [sum(w * x for w, x in zip(row, vector)) for row in matrix]


def pruned_output_drift(dense_matrix, pruned_matrix, sample_inputs):
    """Largest output change the pruning causes, over sample inputs.

    Runs each sample through the dense and the pruned matrix and returns
    the max absolute output difference. A small drift means the pruned
    model still behaves like the original where it matters.
    """
    if not sample_inputs:
        raise ValueError("need at least one sample input")
    worst = 0.0
    for x in sample_inputs:
        dense_out = _matvec(dense_matrix, x)
        pruned_out = _matvec(pruned_matrix, x)
        worst = max(worst, max(abs(a - b)
                               for a, b in zip(dense_out, pruned_out)))
    return worst


def prune_gate(dense_matrix, pruned_matrix, sample_inputs, tolerance):
    """True when the pruned model's output drift stays within tolerance.

    Returns (passes, drift) so a caller can log the number even when
    the prune is rejected.
    """
    drift = pruned_output_drift(dense_matrix, pruned_matrix, sample_inputs)
    return drift <= tolerance, drift


def prune_matrix_rows(matrix, target_sparsity):
    """Magnitude-prune every row of a matrix to ``target_sparsity``.

    Unstructured per-row pruning: each row keeps its own largest
    weights. Returns (pruned_matrix, masks) with one mask per row.
    """
    pruned = []
    masks = []
    for row in matrix:
        p, m = magnitude_prune(row, target_sparsity)
        pruned.append(p)
        masks.append(m)
    return pruned, masks
