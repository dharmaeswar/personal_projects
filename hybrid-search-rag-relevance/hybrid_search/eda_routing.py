"""Congestion-aware place-and-route prototype (Cadence AI Engineer update).

A small, deterministic stand-in for the ML-assisted routing problem behind
Virtuoso-style place and route: nets must be routed on a grid graph where
each cell has a capacity, already-routed nets create congestion, and a
learned model predicts which cells will overflow so the router can price
them before committing. Everything is synthetic and seeded; no EDA tool,
analog/VLSI design data, or Cadence system is used or claimed.

Pieces:
- ``Grid``: W x H routing grid with per-cell capacity and obstacle cells.
- ``astar_route``: A* shortest path with a per-cell congestion cost, so a
  route trades wirelength against predicted overflow.
- ``CongestionModel``: logistic regression trained from scratch (gradient
  descent) on cell features (usage ratio, neighbour usage, distance to
  obstacles, net demand) to predict overflow probability.
- ``route_nets``: rip-up-free sequential routing of synthetic nets, with
  overflow / wirelength reporting, with and without ML congestion pricing.
"""
from __future__ import annotations

import heapq
import math
import random
from dataclasses import dataclass, field

Cell = tuple[int, int]


@dataclass
class Grid:
    width: int
    height: int
    capacity: int = 2
    obstacles: set[Cell] = field(default_factory=set)
    usage: dict[Cell, int] = field(default_factory=dict)

    def in_bounds(self, c: Cell) -> bool:
        return 0 <= c[0] < self.width and 0 <= c[1] < self.height

    def neighbours(self, c: Cell) -> list[Cell]:
        out = []
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            n = (c[0] + dx, c[1] + dy)
            if self.in_bounds(n) and n not in self.obstacles:
                out.append(n)
        return out

    def usage_ratio(self, c: Cell) -> float:
        return self.usage.get(c, 0) / max(1, self.capacity)

    def overflow_cells(self) -> list[Cell]:
        return [c for c, u in self.usage.items() if u > self.capacity]

    def total_overflow(self) -> int:
        return sum(max(0, u - self.capacity) for u in self.usage.values())

    def commit(self, path: list[Cell]) -> None:
        for c in path:
            self.usage[c] = self.usage.get(c, 0) + 1


def astar_route(grid: Grid, start: Cell, goal: Cell,
                congestion_weight: float = 0.0,
                predicted: dict[Cell, float] | None = None) -> list[Cell]:
    """A* from start to goal; cell cost = 1 + w * congestion(cell).

    Congestion is the predicted overflow probability when ``predicted`` is
    given, else the current usage ratio. Returns [] when unreachable.
    """
    if start in grid.obstacles or goal in grid.obstacles:
        return []

    def congestion(c: Cell) -> float:
        if predicted is not None:
            return predicted.get(c, 0.0)
        return grid.usage_ratio(c)

    def heuristic(c: Cell) -> int:
        return abs(c[0] - goal[0]) + abs(c[1] - goal[1])

    open_heap: list[tuple[float, int, Cell]] = [(heuristic(start), 0, start)]
    came_from: dict[Cell, Cell] = {}
    g_score: dict[Cell, float] = {start: 0.0}
    counter = 0
    while open_heap:
        _, _, current = heapq.heappop(open_heap)
        if current == goal:
            path = [current]
            while current in came_from:
                current = came_from[current]
                path.append(current)
            return list(reversed(path))
        for nxt in grid.neighbours(current):
            step = 1.0 + congestion_weight * congestion(nxt)
            tentative = g_score[current] + step
            if tentative < g_score.get(nxt, math.inf):
                came_from[nxt] = current
                g_score[nxt] = tentative
                counter += 1
                heapq.heappush(
                    open_heap, (tentative + heuristic(nxt), counter, nxt))
    return []


def cell_features(grid: Grid, c: Cell, demand: float) -> list[float]:
    """Features for the congestion model: usage, neighbour usage, obstacle
    proximity, and remaining net demand."""
    neigh = grid.neighbours(c)
    neigh_usage = (sum(grid.usage_ratio(n) for n in neigh) / len(neigh)
                   if neigh else 0.0)
    near_obstacle = 1.0 if any(
        (c[0] + dx, c[1] + dy) in grid.obstacles
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))) else 0.0
    return [1.0, grid.usage_ratio(c), neigh_usage, near_obstacle, demand]


class CongestionModel:
    """Logistic regression from scratch: P(cell overflows by end of routing)."""

    def __init__(self, n_features: int = 5, lr: float = 0.5,
                 epochs: int = 300) -> None:
        self.weights = [0.0] * n_features
        self.lr = lr
        self.epochs = epochs

    @staticmethod
    def _sigmoid(z: float) -> float:
        if z < -30:
            return 0.0
        if z > 30:
            return 1.0
        return 1.0 / (1.0 + math.exp(-z))

    def predict_one(self, features: list[float]) -> float:
        return self._sigmoid(sum(w * x for w, x in zip(self.weights, features)))

    def fit(self, X: list[list[float]], y: list[int]) -> "CongestionModel":
        if not X:
            return self
        n = len(X)
        for _ in range(self.epochs):
            grad = [0.0] * len(self.weights)
            for xi, yi in zip(X, y):
                err = self.predict_one(xi) - yi
                for j in range(len(grad)):
                    grad[j] += err * xi[j] / n
            for j in range(len(self.weights)):
                self.weights[j] -= self.lr * grad[j]
        return self

    def accuracy(self, X: list[list[float]], y: list[int]) -> float:
        if not X:
            return 0.0
        correct = sum(1 for xi, yi in zip(X, y)
                      if (self.predict_one(xi) >= 0.5) == bool(yi))
        return correct / len(X)


def synthetic_nets(seed: int = 7, n_nets: int = 40,
                   width: int = 16, height: int = 12,
                   obstacles: set[Cell] | None = None) -> list[tuple[Cell, Cell]]:
    rng = random.Random(seed)
    blocked = obstacles or set()
    nets: list[tuple[Cell, Cell]] = []
    while len(nets) < n_nets:
        a = (rng.randrange(width), rng.randrange(height))
        b = (rng.randrange(width), rng.randrange(height))
        if a != b and a not in blocked and b not in blocked:
            nets.append((a, b))
    return nets


def default_obstacles() -> set[Cell]:
    """A macro block in the middle of the die, like a placed IP block."""
    return {(x, y) for x in range(7, 10) for y in range(4, 8)}


def route_nets(grid: Grid, nets: list[tuple[Cell, Cell]],
               congestion_weight: float = 0.0,
               model: CongestionModel | None = None) -> dict:
    """Route nets sequentially; optionally price cells by predicted overflow."""
    wirelength = 0
    routed = 0
    for i, (start, goal) in enumerate(nets):
        predicted = None
        if model is not None:
            demand = (len(nets) - i) / max(1, len(nets))
            predicted = {
                (x, y): model.predict_one(
                    cell_features(grid, (x, y), demand))
                for x in range(grid.width) for y in range(grid.height)
                if (x, y) not in grid.obstacles
            }
        path = astar_route(grid, start, goal,
                           congestion_weight=congestion_weight,
                           predicted=predicted)
        if path:
            routed += 1
            wirelength += len(path) - 1
            grid.commit(path)
    return {
        "routed": routed,
        "nets": len(nets),
        "wirelength": wirelength,
        "overflow_cells": len(grid.overflow_cells()),
        "total_overflow": grid.total_overflow(),
    }


def train_congestion_model(seed: int = 11) -> tuple[CongestionModel, float]:
    """Train on synthetic mid-routing snapshots labelled by final overflow."""
    obstacles = default_obstacles()
    nets = synthetic_nets(seed=seed, obstacles=obstacles)
    grid = Grid(16, 12, capacity=2, obstacles=set(obstacles))
    snapshots: list[tuple[Cell, list[float]]] = []
    half = len(nets) // 2
    for i, (start, goal) in enumerate(nets):
        if i == half:
            demand = 0.5
            for x in range(grid.width):
                for y in range(grid.height):
                    c = (x, y)
                    if c not in grid.obstacles:
                        snapshots.append((c, cell_features(grid, c, demand)))
        path = astar_route(grid, start, goal)
        if path:
            grid.commit(path)
    overflow = set(grid.overflow_cells())
    X = [f for _, f in snapshots]
    y = [1 if c in overflow else 0 for c, _ in snapshots]
    model = CongestionModel().fit(X, y)
    return model, model.accuracy(X, y)


def compare_routing(seed: int = 7) -> dict:
    """Shortest-path routing vs ML congestion-priced routing, same nets."""
    obstacles = default_obstacles()
    nets = synthetic_nets(seed=seed, obstacles=obstacles)
    plain_grid = Grid(16, 12, capacity=2, obstacles=set(obstacles))
    plain = route_nets(plain_grid, nets, congestion_weight=0.0)
    model, acc = train_congestion_model()
    ml_grid = Grid(16, 12, capacity=2, obstacles=set(obstacles))
    ml = route_nets(ml_grid, nets, congestion_weight=4.0, model=model)
    return {"plain": plain, "ml_priced": ml, "model_accuracy": round(acc, 3)}


if __name__ == "__main__":
    print(compare_routing())
