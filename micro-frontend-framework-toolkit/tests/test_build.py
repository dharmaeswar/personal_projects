import pytest

from mfe.build import BuildSimulator, Module, ModuleGraph


def _graph():
    return ModuleGraph(
        [
            Module(name="app", size_kb=40, imports=["shell", "react"]),
            Module(name="shell", size_kb=25, imports=["tokens", "react"]),
            Module(name="tokens", size_kb=5, imports=[]),
            Module(name="react", size_kb=120, imports=[], shared=True),
        ]
    )


def test_load_order_is_dependencies_first():
    order = _graph().load_order("app")
    assert order.index("tokens") < order.index("shell") < order.index("app")
    assert order.index("react") < order.index("app")


def test_missing_import_flagged():
    graph = ModuleGraph([Module(name="app", size_kb=10, imports=["ghost"])])
    assert any("missing module 'ghost'" in e for e in graph.errors())


def test_cycle_flagged():
    graph = ModuleGraph(
        [
            Module(name="a", size_kb=1, imports=["b"]),
            Module(name="b", size_kb=1, imports=["a"]),
        ]
    )
    assert any("import cycle" in e for e in graph.errors())


def test_build_splits_vendor_chunk():
    result = BuildSimulator(budget_kb=250).build(_graph(), "app")
    assert result.chunks["vendor"] == ["react"]
    assert result.chunk_sizes_kb["vendor"] == 120
    assert result.initial_kb == 190
    assert result.within_budget is True


def test_over_budget_build_fails_gate():
    result = BuildSimulator(budget_kb=100).build(_graph(), "app")
    assert result.within_budget is False


def test_missing_entry_reported():
    result = BuildSimulator().build(_graph(), "nope")
    assert any("entry module 'nope'" in e for e in result.errors)


def test_affected_by_change_is_transitive():
    affected = _graph().affected_by_change("tokens")
    assert affected == ["app", "shell", "tokens"]


def test_hot_reload_scales_with_affected_work():
    sim = BuildSimulator()
    graph = _graph()
    leaf = sim.hot_reload_ms(graph, "tokens")
    # tokens change touches tokens(5) + shell(25) + app(40) = 70KB, 3 modules
    assert leaf == 40 + 8 * 3 + 2 * 70
    root = sim.hot_reload_ms(graph, "app")
    assert root == 40 + 8 * 1 + 2 * 40
    assert leaf > root


def test_hot_reload_unknown_module():
    with pytest.raises(KeyError):
        BuildSimulator().hot_reload_ms(_graph(), "ghost")
