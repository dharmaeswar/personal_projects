"""Tests for the compute-graph front end (added Dec 6, 2026, Amazon Neuron)."""

import numpy as np
import pytest

from gpu_kernel_compiler import compile_graph, run_kernel
from gpu_kernel_compiler.graph import (
    Graph,
    Node,
    compile_graph as compile_graph_fn,
    fold_constants,
    fuse_elementwise,
    lower_to_dsl,
)


def _saxpy_graph():
    # out = a * s + b, with s a scalar const.
    return Graph(
        (
            Node("a", "input"),
            Node("b", "input"),
            Node("s", "const", (), 2.5),
            Node("t", "mul", ("a", "s")),
            Node("out", "add", ("t", "b")),
        ),
        ("out",),
    )


def test_saxpy_graph_compiles_and_matches_numpy():
    result = compile_graph(_saxpy_graph())
    assert result["ops_before"] == 2
    assert result["fused_nodes"] == 1
    assert result["ops_after"] == 1
    assert len(result["opencl"]) == 1
    assert "__kernel" in result["opencl"][0]
    assert "fused_out" in result["opencl"][0]
    # Execute the compiled kernel against a NumPy reference.
    from gpu_kernel_compiler import compile_kernel

    _, opencl = compile_kernel(result["dsl"][0])
    kernel, _ = compile_kernel(result["dsl"][0])
    rng = np.random.default_rng(0)
    a = rng.normal(size=64)
    b = rng.normal(size=64)
    out = run_kernel(kernel, 64, a=a.tolist(), b=b.tolist(), s=2.5)
    expected = a * 2.5 + b
    assert np.max(np.abs(np.array(out) - expected)) < 1e-5


def test_fusion_inlines_single_consumer_chain():
    # a * 2 + b, then * 3: two intermediates, both single-consumer.
    graph = Graph(
        (
            Node("a", "input"),
            Node("b", "input"),
            Node("c2", "const", (), 2.0),
            Node("c3", "const", (), 3.0),
            Node("t1", "mul", ("a", "c2")),
            Node("t2", "add", ("t1", "b")),
            Node("out", "mul", ("t2", "c3")),
        ),
        ("out",),
    )
    fused, count = fuse_elementwise(graph)
    assert count == 2
    assert fused.op_count() == 1
    dsl = lower_to_dsl(fused)[0]
    assert "t1" not in dsl and "t2" not in dsl
    assert "a[i]" in dsl and "b[i]" in dsl


def test_multi_consumer_node_is_not_fused():
    # t is used by two outputs' worth of work: out1 = t + a, out2 path
    # uses t too, so t must stay materialised as a let.
    graph = Graph(
        (
            Node("a", "input"),
            Node("b", "input"),
            Node("c", "const", (), 2.0),
            Node("t", "mul", ("a", "c")),
            Node("out", "add", ("t", "b")),
        ),
        ("out",),
    )
    # Give t a second consumer so it is not fusible.
    graph2 = Graph(
        graph.nodes
        + (Node("out2", "add", ("t", "a")),),
        ("out", "out2"),
    )
    fused, count = fuse_elementwise(graph2)
    assert "t" not in fused.fused
    assert count == 0


def test_constant_folding():
    # (2 * 3) + a: the 2*3 folds to the const 6 before lowering.
    graph = Graph(
        (
            Node("a", "input"),
            Node("c2", "const", (), 2.0),
            Node("c3", "const", (), 3.0),
            Node("t", "mul", ("c2", "c3")),
            Node("out", "add", ("t", "a")),
        ),
        ("out",),
    )
    folded = fold_constants(graph)
    assert folded.node("t").op == "const"
    assert folded.node("t").value == pytest.approx(6.0)
    dsl = lower_to_dsl(folded)[0]
    assert "6" in dsl


def test_constant_folding_does_not_fold_inputs():
    folded = fold_constants(_saxpy_graph())
    assert folded.node("t").op == "mul"
    assert folded.node("out").op == "add"


def test_lowering_rejects_non_elementwise_output():
    graph = Graph((Node("a", "input"),), ("a",))
    with pytest.raises(ValueError):
        lower_to_dsl(graph)


def test_lowering_rejects_multiple_outputs():
    graph = Graph(
        (
            Node("a", "input"),
            Node("b", "input"),
            Node("o1", "add", ("a", "b")),
            Node("o2", "mul", ("a", "b")),
        ),
        ("o1", "o2"),
    )
    with pytest.raises(ValueError):
        lower_to_dsl(graph)


def test_graph_rejects_unknown_input():
    with pytest.raises(ValueError):
        Graph(
            (Node("a", "input"), Node("out", "add", ("a", "ghost"))),
            ("out",),
        )


def test_graph_rejects_cycle():
    with pytest.raises(ValueError):
        Graph(
            (
                Node("a", "input"),
                Node("x", "add", ("y", "a")),
                Node("y", "add", ("x", "a")),
            ),
            ("x",),
        )


def test_graph_rejects_duplicate_names():
    with pytest.raises(ValueError):
        Graph(
            (Node("a", "input"), Node("a", "input")),
            ("a",),
        )


def test_node_rejects_bad_shapes():
    with pytest.raises(ValueError):
        Node("c", "const", ("a",), 1.0)
    with pytest.raises(ValueError):
        Node("s", "scale", ("a",))
    with pytest.raises(ValueError):
        Node("m", "mul", ())


def test_compile_graph_reports_fusion_win():
    result = compile_graph_fn(_saxpy_graph())
    assert result["ops_before"] == 2
    assert result["ops_after"] == 1
    assert result["fused_nodes"] == 1
    assert result["dsl"][0].startswith("kernel fused_out(")
