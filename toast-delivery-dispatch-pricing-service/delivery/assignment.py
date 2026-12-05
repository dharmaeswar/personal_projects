"""Batch dispatch assignment: exact min-cost matching plus a metaheuristic.

Dispatching decides a whole batch at once: which driver takes which
order. Matching one order at a time can strand later orders, so this
module solves the batch as an assignment problem over a cost matrix
(rows = orders, columns = drivers, ``None`` = that driver cannot take
that order):

- ``hungarian`` — exact minimum-cost bipartite matching (Kuhn-Munkres,
  O(n^3)), for batches small enough to solve exactly.
- ``simulated_annealing`` — a metaheuristic for large batches: start
  from a greedy assignment, then random swaps accepted on a cooling
  schedule, so it can escape local minima the greedy start falls into.
- ``optimize_dispatch`` — picks the exact solver for small batches and
  the metaheuristic for large ones. Orders with no eligible driver are
  listed as unassigned instead of forced onto a bad match.

Costs are plain floats; lower is better. All data here is synthetic and
seeded. Nothing in this module models any real dispatch system.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

# Cost used for a forbidden (driver, order) pair inside the solver.
# Real costs in this service are small scores, so BIG is safely above
# any feasible total while staying finite for arithmetic.
BIG = 1e9
# Exact solver below this batch size (max of orders, drivers); above
# it the metaheuristic runs instead.
EXACT_LIMIT = 12
# Penalty added per unassigned order when the metaheuristic compares
# candidate assignments, so it prefers assigning over leaving orders out.
UNASSIGNED_PENALTY = 1e6


@dataclass
class AssignmentResult:
    """Outcome of a batch dispatch optimization."""
    pairs: list  # [(order_index, driver_index), ...] sorted by order
    total_cost: float
    unassigned_orders: list = field(default_factory=list)
    method: str = ""


def _validate(cost_matrix) -> tuple[int, int]:
    """Check the matrix shape and values; return (n_orders, n_drivers)."""
    if not isinstance(cost_matrix, list):
        raise ValueError("cost_matrix must be a list of rows")
    if not cost_matrix:
        return 0, 0
    n_cols = len(cost_matrix[0])
    for row in cost_matrix:
        if not isinstance(row, list) or len(row) != n_cols:
            raise ValueError("cost_matrix rows must all have the same length")
        for c in row:
            if c is not None and (not isinstance(c, (int, float))
                                  or isinstance(c, bool)
                                  or math.isnan(c) or math.isinf(c)):
                raise ValueError("costs must be finite numbers or None")
    return len(cost_matrix), n_cols


def _cost_or_big(cost_matrix, i: int, j: int) -> float:
    c = cost_matrix[i][j]
    return BIG if c is None else float(c)


def hungarian(cost_matrix) -> AssignmentResult:
    """Exact minimum-cost assignment (Kuhn-Munkres, O(n^3)).

    Handles rectangular matrices and forbidden cells (``None``). Pairs
    are returned sorted by order index; orders that cannot be matched
    to any eligible driver appear in ``unassigned_orders``.
    """
    n_orders, n_drivers = _validate(cost_matrix)
    if n_orders == 0 or n_drivers == 0:
        return AssignmentResult(pairs=[], total_cost=0.0,
                                unassigned_orders=list(range(n_orders)),
                                method="hungarian")
    n = max(n_orders, n_drivers)
    # 1-indexed square cost matrix; dummy rows/columns cost 0 so the
    # solver may leave real orders or drivers unmatched for free.
    a = [[0.0] * (n + 1) for _ in range(n + 1)]
    for i in range(n_orders):
        for j in range(n_drivers):
            a[i + 1][j + 1] = _cost_or_big(cost_matrix, i, j)
    u = [0.0] * (n + 1)
    v = [0.0] * (n + 1)
    p = [0] * (n + 1)  # p[j] = row assigned to column j
    way = [0] * (n + 1)
    for i in range(1, n + 1):
        p[0] = i
        j0 = 0
        minv = [math.inf] * (n + 1)
        used = [False] * (n + 1)
        while True:
            used[j0] = True
            i0 = p[j0]
            delta = math.inf
            j1 = 0
            for j in range(1, n + 1):
                if used[j]:
                    continue
                cur = a[i0][j] - u[i0] - v[j]
                if cur < minv[j]:
                    minv[j] = cur
                    way[j] = j0
                if minv[j] < delta:
                    delta = minv[j]
                    j1 = j
            for j in range(n + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while j0:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
    pairs = []
    total = 0.0
    matched_orders = set()
    for j in range(1, n + 1):
        i = p[j]
        if 1 <= i <= n_orders and 1 <= j <= n_drivers:
            c = cost_matrix[i - 1][j - 1]
            if c is not None:
                pairs.append((i - 1, j - 1))
                total += float(c)
                matched_orders.add(i - 1)
    pairs.sort()
    unassigned = [i for i in range(n_orders) if i not in matched_orders]
    return AssignmentResult(pairs=pairs, total_cost=total,
                            unassigned_orders=unassigned,
                            method="hungarian")


def _greedy(cost_matrix, n_orders: int, n_drivers: int) -> list:
    """Greedy start: each order takes its cheapest still-free driver."""
    assign = [-1] * n_orders
    taken = set()
    for i in range(n_orders):
        best_j, best_c = -1, math.inf
        for j in range(n_drivers):
            c = cost_matrix[i][j]
            if c is None or j in taken:
                continue
            if float(c) < best_c:
                best_j, best_c = j, float(c)
        if best_j >= 0:
            assign[i] = best_j
            taken.add(best_j)
    return assign


def _assignment_cost(assign, cost_matrix) -> float:
    """Total cost of an assignment, penalizing each unassigned order."""
    total = 0.0
    for i, j in enumerate(assign):
        if j < 0:
            total += UNASSIGNED_PENALTY
        else:
            total += float(cost_matrix[i][j])
    return total


def simulated_annealing(cost_matrix, seed: int = 42,
                        iterations: int = 2000) -> AssignmentResult:
    """Metaheuristic batch assignment (simulated annealing).

    Starts from a greedy assignment, then proposes random swaps (two
    orders exchange drivers) or reassignments (one order moves to a
    free eligible driver), accepting worse moves with probability
    exp(-delta / T) on a geometric cooling schedule. Seeded, so the
    same input always returns the same assignment.
    """
    n_orders, n_drivers = _validate(cost_matrix)
    if n_orders == 0 or n_drivers == 0:
        return AssignmentResult(pairs=[], total_cost=0.0,
                                unassigned_orders=list(range(n_orders)),
                                method="simulated-annealing")
    if iterations < 1:
        raise ValueError("iterations must be >= 1")
    rng = random.Random(seed)
    current = _greedy(cost_matrix, n_orders, n_drivers)
    current_cost = _assignment_cost(current, cost_matrix)
    best = list(current)
    best_cost = current_cost
    t_start, t_end = 10.0, 0.01
    for step in range(iterations):
        temp = t_start * (t_end / t_start) ** (step / max(iterations - 1, 1))
        nxt = list(current)
        if rng.random() < 0.5:
            # Swap the drivers of two orders.
            i, k = rng.sample(range(n_orders), 2)
            nxt[i], nxt[k] = nxt[k], nxt[i]
        else:
            # Move one order to a free eligible driver (or unassign it).
            i = rng.randrange(n_orders)
            options = [j for j in range(n_drivers)
                       if cost_matrix[i][j] is not None
                       and j not in nxt]
            if options:
                nxt[i] = rng.choice(options)
            else:
                nxt[i] = -1
        # A swap can hand an order a driver it cannot use; reject it.
        if any(j >= 0 and cost_matrix[i][j] is None
               for i, j in enumerate(nxt)):
            continue
        # One driver per order: a swap keeps that true, a move picks a
        # free driver, so duplicates cannot appear; guard anyway.
        used = [j for j in nxt if j >= 0]
        if len(set(used)) != len(used):
            continue
        new_cost = _assignment_cost(nxt, cost_matrix)
        delta = new_cost - current_cost
        if delta <= 0 or rng.random() < math.exp(-delta / max(temp, 1e-9)):
            current, current_cost = nxt, new_cost
            if new_cost < best_cost:
                best, best_cost = list(nxt), new_cost
    pairs = sorted((i, j) for i, j in enumerate(best) if j >= 0)
    total = sum(float(cost_matrix[i][j]) for i, j in pairs)
    unassigned = [i for i, j in enumerate(best) if j < 0]
    return AssignmentResult(pairs=pairs, total_cost=total,
                            unassigned_orders=unassigned,
                            method="simulated-annealing")


def optimize_dispatch(cost_matrix, method: str = "auto",
                      seed: int = 42,
                      iterations: int = 2000) -> AssignmentResult:
    """Solve a batch dispatch: exact Hungarian for small batches, the
    simulated-annealing metaheuristic for large ones. ``method`` may
    force ``"hungarian"`` or ``"simulated-annealing"``."""
    n_orders, n_drivers = _validate(cost_matrix)
    if method not in ("auto", "hungarian", "simulated-annealing"):
        raise ValueError("method must be auto, hungarian or "
                         "simulated-annealing")
    if method == "hungarian" or (
            method == "auto" and max(n_orders, n_drivers) <= EXACT_LIMIT):
        return hungarian(cost_matrix)
    return simulated_annealing(cost_matrix, seed=seed,
                               iterations=iterations)
