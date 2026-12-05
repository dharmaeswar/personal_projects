"""Tests for delivery.assignment: exact matching and the metaheuristic."""
import itertools

import pytest

from delivery.assignment import (AssignmentResult, hungarian,
                                 optimize_dispatch, simulated_annealing)


def brute_force_total(cost):
    """Best feasible total by enumerating every matching (small only)."""
    n_orders = len(cost)
    n_drivers = len(cost[0]) if n_orders else 0
    best = None
    for perm in itertools.permutations(range(n_drivers),
                                       min(n_orders, n_drivers)):
        total, ok = 0.0, True
        for i, j in enumerate(perm):
            if cost[i][j] is None:
                ok = False
                break
            total += cost[i][j]
        if ok and (best is None or total < best):
            best = total
    return best


def test_hungarian_matches_brute_force_on_3x3():
    cost = [[9, 2, 7], [6, 4, 3], [5, 8, 1]]
    result = hungarian(cost)
    assert result.method == "hungarian"
    assert result.total_cost == pytest.approx(brute_force_total(cost))
    assert result.total_cost == pytest.approx(9.0)  # 2 + 6 + 1
    assert sorted(i for i, _ in result.pairs) == [0, 1, 2]
    assert result.unassigned_orders == []


def test_hungarian_more_orders_than_drivers_leaves_one_unassigned():
    cost = [[4, 1], [2, 3], [5, 2]]
    result = hungarian(cost)
    assert result.total_cost == pytest.approx(3.0)  # orders 1->0, 0->1
    assert result.pairs == [(0, 1), (1, 0)]
    assert result.unassigned_orders == [2]


def test_hungarian_more_drivers_than_orders():
    cost = [[4, 1, 9], [2, 3, 8]]
    result = hungarian(cost)
    assert result.total_cost == pytest.approx(3.0)
    assert result.pairs == [(0, 1), (1, 0)]
    assert result.unassigned_orders == []


def test_hungarian_never_assigns_forbidden_pair():
    cost = [[None, 5], [3, None]]
    result = hungarian(cost)
    assert result.pairs == [(0, 1), (1, 0)]
    assert result.total_cost == pytest.approx(8.0)


def test_hungarian_order_with_no_eligible_driver_is_unassigned():
    cost = [[None, None], [3, 4]]
    result = hungarian(cost)
    assert result.pairs == [(1, 0)]
    assert result.total_cost == pytest.approx(3.0)
    assert result.unassigned_orders == [0]


def test_hungarian_empty_matrix():
    result = hungarian([])
    assert isinstance(result, AssignmentResult)
    assert result.pairs == [] and result.total_cost == 0.0
    assert result.unassigned_orders == []


def test_hungarian_rejects_bad_input():
    with pytest.raises(ValueError):
        hungarian([[1, 2], [3]])
    with pytest.raises(ValueError):
        hungarian([[None, float("nan")], [3, 4]])


def test_hungarian_handles_negative_costs():
    # The dispatch score (2*distance - 5*rating + 10*load) can go
    # negative for close, highly rated drivers; the exact solver must
    # still return the true optimum.
    cost = [[-4.0, 3.0], [1.0, -2.0]]
    result = hungarian(cost)
    assert result.total_cost == pytest.approx(-6.0)
    assert result.pairs == [(0, 0), (1, 1)]


def test_simulated_annealing_reaches_optimum_on_small_matrix():
    cost = [[9, 2, 7, 5], [6, 4, 3, 8], [5, 8, 1, 4], [7, 6, 9, 2]]
    result = simulated_annealing(cost, seed=42, iterations=2000)
    assert result.method == "simulated-annealing"
    assert result.total_cost == pytest.approx(brute_force_total(cost))
    assert result.unassigned_orders == []


def test_simulated_annealing_is_deterministic_for_a_seed():
    cost = [[9, 2, 7], [6, 4, 3], [5, 8, 1]]
    first = simulated_annealing(cost, seed=7, iterations=500)
    second = simulated_annealing(cost, seed=7, iterations=500)
    assert first.pairs == second.pairs
    assert first.total_cost == second.total_cost


def test_simulated_annealing_respects_forbidden_pairs():
    cost = [[None, 5, 9], [3, None, 8], [4, 6, None]]
    result = simulated_annealing(cost, seed=3, iterations=1000)
    for i, j in result.pairs:
        assert cost[i][j] is not None
    assert result.total_cost == pytest.approx(17.0)  # 5 + 8 + 4


def test_optimize_dispatch_auto_picks_exact_for_small_batches():
    result = optimize_dispatch([[9, 2], [6, 4]])
    assert result.method == "hungarian"
    assert result.total_cost == pytest.approx(8.0)


def test_optimize_dispatch_auto_picks_metaheuristic_for_large_batches():
    cost = [[(i * 7 + j * 3) % 11 + 1 for j in range(15)]
            for i in range(15)]
    result = optimize_dispatch(cost, seed=11, iterations=3000)
    assert result.method == "simulated-annealing"
    assert len(result.pairs) == 15
    assert result.unassigned_orders == []
    # Metaheuristic must not do worse than its greedy start.
    from delivery.assignment import _assignment_cost, _greedy
    greedy_total = _assignment_cost(_greedy(cost, 15, 15), cost)
    assert result.total_cost <= greedy_total
