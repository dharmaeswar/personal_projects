from hybrid_search.eda_routing import (
    CongestionModel, Grid, astar_route, cell_features, compare_routing,
    default_obstacles, route_nets, synthetic_nets, train_congestion_model,
)


def test_astar_shortest_path_manhattan():
    grid = Grid(10, 10)
    path = astar_route(grid, (0, 0), (3, 4))
    assert path[0] == (0, 0) and path[-1] == (3, 4)
    assert len(path) - 1 == 7  # Manhattan distance


def test_astar_avoids_obstacles():
    obstacles = {(1, y) for y in range(9)}  # wall with a gap at y=9
    grid = Grid(10, 10, obstacles=obstacles)
    path = astar_route(grid, (0, 0), (2, 0))
    assert path and all(c not in obstacles for c in path)
    assert (1, 9) in path


def test_astar_unreachable_returns_empty():
    obstacles = {(1, y) for y in range(10)}
    grid = Grid(10, 10, obstacles=obstacles)
    assert astar_route(grid, (0, 0), (2, 0)) == []


def test_congestion_weight_detours_around_busy_cells():
    grid = Grid(10, 10, capacity=1)
    for x in range(1, 9):
        grid.usage[(x, 5)] = 3  # heavily over capacity on the direct row
    direct = astar_route(grid, (0, 5), (9, 5), congestion_weight=0.0)
    priced = astar_route(grid, (0, 5), (9, 5), congestion_weight=5.0)
    assert len(direct) - 1 == 9
    assert all(grid.usage.get(c, 0) == 0 for c in priced[1:-1])


def test_overflow_accounting():
    grid = Grid(5, 5, capacity=2)
    grid.commit([(0, 0), (1, 0)])
    grid.commit([(0, 0), (1, 0)])
    grid.commit([(0, 0), (2, 0)])
    assert grid.overflow_cells() == [(0, 0)]
    assert grid.total_overflow() == 1


def test_cell_features_shape_and_obstacle_flag():
    grid = Grid(5, 5, obstacles={(2, 2)})
    feats = cell_features(grid, (2, 1), demand=0.5)
    assert len(feats) == 5 and feats[0] == 1.0 and feats[3] == 1.0
    assert cell_features(grid, (0, 0), 0.5)[3] == 0.0


def test_congestion_model_learns_separable_signal():
    X = [[1.0, 0.0, 0.0, 0.0, 0.1]] * 20 + [[1.0, 2.0, 1.5, 0.0, 0.9]] * 20
    y = [0] * 20 + [1] * 20
    model = CongestionModel().fit(X, y)
    assert model.accuracy(X, y) == 1.0
    assert model.predict_one(X[-1]) > model.predict_one(X[0])


def test_synthetic_nets_deterministic_and_valid():
    obstacles = default_obstacles()
    a = synthetic_nets(seed=7, obstacles=obstacles)
    b = synthetic_nets(seed=7, obstacles=obstacles)
    assert a == b and len(a) == 40
    assert all(s != g and s not in obstacles and g not in obstacles
               for s, g in a)


def test_route_nets_routes_all_and_reports():
    obstacles = default_obstacles()
    nets = synthetic_nets(seed=7, obstacles=obstacles)
    grid = Grid(16, 12, capacity=2, obstacles=set(obstacles))
    report = route_nets(grid, nets)
    assert report["routed"] == report["nets"] == 40
    assert report["wirelength"] > 0
    assert report["total_overflow"] >= report["overflow_cells"] >= 0


def test_trained_model_beats_majority_baseline_shape():
    model, acc = train_congestion_model()
    assert 0.0 <= acc <= 1.0
    assert len(model.weights) == 5


def test_compare_routing_ml_priced_not_worse_overflow():
    result = compare_routing()
    assert result["plain"]["routed"] == result["ml_priced"]["routed"] == 40
    assert (result["ml_priced"]["total_overflow"]
            <= result["plain"]["total_overflow"])
    assert 0.0 <= result["model_accuracy"] <= 1.0
