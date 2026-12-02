"""Tests for magnitude pruning and the prune gate."""

import pytest

from inference_optimizer.pruning import (
    magnitude_prune,
    prune_gate,
    prune_matrix_rows,
    pruned_output_drift,
    sparsity,
    structured_prune_rows,
)


def test_magnitude_prune_hits_target_sparsity():
    weights = [0.1, -2.0, 0.05, 1.5, -0.02, 0.8]
    pruned, mask = magnitude_prune(weights, 0.5)
    assert sparsity(pruned) == pytest.approx(0.5)
    assert mask == [0, 1, 0, 1, 0, 1]  # smallest three removed
    assert pruned[1] == -2.0 and pruned[3] == 1.5


def test_magnitude_prune_zero_sparsity_keeps_everything():
    weights = [0.3, -0.4, 0.2]
    pruned, mask = magnitude_prune(weights, 0.0)
    assert pruned == weights
    assert mask == [1, 1, 1]


def test_magnitude_prune_full_sparsity_zeroes_everything():
    pruned, mask = magnitude_prune([0.3, -0.4], 1.0)
    assert pruned == [0.0, 0.0]
    assert mask == [0, 0]


def test_magnitude_prune_does_not_modify_input():
    weights = [0.1, -2.0, 0.05]
    magnitude_prune(weights, 0.5)
    assert weights == [0.1, -2.0, 0.05]


def test_magnitude_prune_sparsity_bounds_checked():
    with pytest.raises(ValueError):
        magnitude_prune([1.0, 2.0], 1.5)
    with pytest.raises(ValueError):
        magnitude_prune([], 0.5)


def test_sparsity_counts_zeros():
    assert sparsity([0.0, 1.0, 0.0, 0.0, 2.0]) == pytest.approx(0.6)
    assert sparsity([[0.0, 1.0], [0.0, 0.0]]) == pytest.approx(0.75)


def test_structured_prune_drops_smallest_norm_rows():
    matrix = [[3.0, 4.0], [0.1, 0.1], [1.0, 0.0]]
    pruned, kept = structured_prune_rows(matrix, 1 / 3)
    assert kept == [0, 2]  # row 1 (norm 0.14) dropped, rows 0 and 2 kept
    assert pruned == [[3.0, 4.0], [1.0, 0.0]]


def test_structured_prune_zero_sparsity_keeps_all_rows():
    matrix = [[1.0], [2.0]]
    pruned, kept = structured_prune_rows(matrix, 0.0)
    assert pruned == matrix
    assert kept == [0, 1]


def test_pruned_output_drift_is_zero_without_pruning():
    matrix = [[1.0, 2.0], [0.5, -1.0]]
    assert pruned_output_drift(matrix, matrix, [[1.0, 1.0]]) == 0.0


def test_pruned_output_drift_grows_with_sparsity():
    matrix = [[1.0, 2.0], [0.5, -1.0]]
    samples = [[1.0, 1.0], [2.0, -1.0]]
    light, _ = prune_matrix_rows(matrix, 0.25)
    heavy, _ = prune_matrix_rows(matrix, 0.75)
    assert (pruned_output_drift(matrix, light, samples)
            <= pruned_output_drift(matrix, heavy, samples))


def test_prune_gate_passes_with_loose_tolerance():
    matrix = [[1.0, 2.0], [0.5, -1.0]]
    pruned, _ = prune_matrix_rows(matrix, 0.5)
    passes, drift = prune_gate(matrix, pruned, [[1.0, 1.0]], tolerance=10.0)
    assert passes is True
    assert drift >= 0.0


def test_prune_gate_fails_with_tiny_tolerance():
    matrix = [[1.0, 2.0], [0.5, -1.0]]
    pruned, _ = prune_matrix_rows(matrix, 0.5)
    passes, drift = prune_gate(matrix, pruned, [[1.0, 1.0]], tolerance=1e-9)
    assert passes is False
    assert drift > 0


def test_prune_matrix_rows_keeps_row_sparsity():
    matrix = [[0.1, -2.0, 0.05, 1.5], [0.9, 0.2, -1.1, 0.3]]
    pruned, masks = prune_matrix_rows(matrix, 0.5)
    assert all(sparsity(row) == pytest.approx(0.5) for row in pruned)
    assert masks[0] == [0, 1, 0, 1]
