"""Compute-graph IR and fusion for an ML accelerator graph compiler.

A graph compiler for an ML accelerator (the AWS Neuron style) does not
compile one kernel at a time: it takes the model's compute graph, fuses
chains of elementwise ops into single kernels so intermediates never
touch memory, folds constants, and only then lowers each fused group to
a kernel in the DSL this package already compiles to OpenCL C.

This module is that front end at small scale, for elementwise graphs
(add, sub, mul, div, scale by a constant) over one array:

- :class:`Graph` — nodes plus outputs, validated acyclic with all
  inputs resolving.
- :func:`fold_constants` — evaluate const-only subgraphs to constants.
- :func:`fuse_elementwise` — drop elementwise intermediates that have
  exactly one consumer; they are inlined when the fused group is
  lowered, so they never become a kernel launch or a memory round trip.
  A node with several consumers stays materialised as a ``let``.
- :func:`lower_to_dsl` — emit one DSL kernel per graph output, with the
  fused chain inlined as a single expression.
- :func:`compile_graph` — fuse, fold, lower, then run the existing
  :func:`compile_kernel` pipeline; returns the OpenCL C plus fusion
  stats so the win is measured, not asserted.

Everything is a model of the problem, not a claim about real hardware:
shapes are symbolic, values are plain floats, and the "accelerator" is
the virtual-GPU simulator in :mod:`gpu_kernel_compiler.simulator`.
"""

from dataclasses import dataclass, field

ELEMENTWISE_OPS = ("add", "sub", "mul", "div", "scale")


@dataclass(frozen=True)
class Node:
    """One compute-graph node.

    ``op`` is one of ``input`` (an array input), ``const`` (a scalar
    constant, ``value`` set), or an elementwise op in
    :data:`ELEMENTWISE_OPS`. ``inputs`` names the nodes this node reads.
    ``folded`` marks a const produced by :func:`fold_constants`: it is
    rendered as a literal, while a user-supplied const stays a scalar
    kernel parameter the caller passes.
    """

    name: str
    op: str
    inputs: tuple = ()
    value: float = 0.0
    folded: bool = False

    def __post_init__(self):
        if self.op == "const" and self.inputs:
            raise ValueError("a const node takes no inputs")
        if self.op == "input" and self.inputs:
            raise ValueError("an input node takes no inputs")
        if self.op in ELEMENTWISE_OPS and not self.inputs:
            raise ValueError(f"elementwise op {self.op!r} needs inputs")
        if self.op == "scale" and len(self.inputs) != 2:
            raise ValueError("scale needs exactly 2 inputs (x, const)")


@dataclass
class Graph:
    """A small compute graph: nodes plus the outputs to lower.

    ``fused`` names nodes that were fused away by
    :func:`fuse_elementwise`: they stay in the node list (so validation
    still resolves every reference) but are inlined at lowering instead
    of becoming a kernel or a ``let``.
    """

    nodes: tuple
    outputs: tuple
    fused: frozenset = frozenset()

    def __post_init__(self):
        names = [n.name for n in self.nodes]
        if len(names) != len(set(names)):
            raise ValueError("duplicate node names")
        by_name = {n.name: n for n in self.nodes}
        for out in self.outputs:
            if out not in by_name:
                raise ValueError(f"output {out!r} is not a node")
        for node in self.nodes:
            for src in node.inputs:
                if src not in by_name:
                    raise ValueError(
                        f"node {node.name!r} reads unknown node {src!r}"
                    )
        # Acyclicity: every node must be reachable from inputs/consts
        # by repeatedly resolving dependencies.
        resolved = {
            n.name for n in self.nodes if n.op in ("input", "const")
        }
        pending = [n for n in self.nodes if n.op not in ("input", "const")]
        while pending:
            progressed = False
            for node in list(pending):
                if all(src in resolved for src in node.inputs):
                    resolved.add(node.name)
                    pending.remove(node)
                    progressed = True
            if not progressed:
                raise ValueError("graph has a cycle")

    def node(self, name):
        """Look a node up by name."""
        for node in self.nodes:
            if node.name == name:
                return node
        raise KeyError(name)

    def consumer_counts(self):
        """How many nodes read each node."""
        counts = {n.name: 0 for n in self.nodes}
        for node in self.nodes:
            for src in node.inputs:
                counts[src] += 1
        for out in self.outputs:
            counts[out] += 1
        return counts

    def op_count(self):
        """Number of elementwise ops (the work the graph does).

        Fused nodes are not counted: their work is inlined into the
        kernel that consumes them, so they cost no extra op.
        """
        return sum(
            1
            for n in self.nodes
            if n.op in ELEMENTWISE_OPS and n.name not in self.fused
        )


def _eval_op(op, values):
    if op == "add":
        return values[0] + values[1]
    if op == "sub":
        return values[0] - values[1]
    if op == "mul":
        return values[0] * values[1]
    if op == "div":
        return values[1] and values[0] / values[1]
    if op == "scale":
        return values[0] * values[1]
    raise ValueError(f"cannot evaluate op {op!r}")


def fold_constants(graph):
    """Replace const-only subgraphs with constant nodes.

    Returns a new graph; nodes that can be evaluated from constants
    alone become ``const`` nodes, so the kernel never computes them.
    """
    by_name = {n.name: n for n in graph.nodes}
    values = {}
    order = []

    def resolve(name, seen):
        if name in values:
            return values[name]
        if name in seen:
            raise ValueError("graph has a cycle")
        node = by_name[name]
        if node.op == "const":
            values[name] = node.value
        elif node.op == "input":
            values[name] = None
        else:
            args = [resolve(src, seen | {name}) for src in node.inputs]
            values[name] = (
                _eval_op(node.op, args) if all(a is not None for a in args)
                else None
            )
        order.append(name)
        return values[name]

    for node in graph.nodes:
        resolve(node.name, set())
    new_nodes = []
    for node in graph.nodes:
        if (
            node.op in ELEMENTWISE_OPS
            and values[node.name] is not None
        ):
            new_nodes.append(
                Node(node.name, "const", (), values[node.name], folded=True)
            )
        else:
            new_nodes.append(node)
    return Graph(tuple(new_nodes), graph.outputs, graph.fused)


def fuse_elementwise(graph):
    """Fuse single-consumer elementwise chains.

    Returns ``(graph, fused_count)``. An elementwise node with exactly
    one consumer is marked fused: it stays in the node list so every
    reference still resolves, but lowering inlines its expression into
    its consumer instead of emitting it as a separate op. Inputs,
    constants, multi-consumer nodes and outputs are never fused.
    """
    counts = graph.consumer_counts()
    fused = frozenset(
        n.name
        for n in graph.nodes
        if n.op in ELEMENTWISE_OPS
        and counts[n.name] == 1
        and n.name not in graph.outputs
    )
    return Graph(graph.nodes, graph.outputs, fused), len(fused)


def _render(name, graph, inlined, lets):
    """Render the expression for ``name`` as DSL source.

    Single-consumer fused nodes are inlined; any other node becomes a
    ``let`` binding recorded in ``lets`` (name -> expression) so it is
    computed once and reused.
    """
    node = graph.node(name)
    if node.op == "input":
        return f"{name}[i]"
    if node.op == "const":
        # A folded const is a compile-time literal; a user const is a
        # scalar parameter passed by the caller.
        return _fmt_num(node.value) if node.folded else name
    if name in inlined:
        parts = [_render(src, graph, inlined, lets) for src in node.inputs]
        return _combine(node.op, parts)
    if name not in lets:
        parts = [_render(src, graph, inlined, lets) for src in node.inputs]
        lets[name] = _combine(node.op, parts)
    return name


def _combine(op, parts):
    if op == "add":
        return f"({parts[0]} + {parts[1]})"
    if op == "sub":
        return f"({parts[0]} - {parts[1]})"
    if op == "mul":
        return f"({parts[0]} * {parts[1]})"
    if op == "div":
        return f"({parts[0]} / {parts[1]})"
    if op == "scale":
        return f"({parts[0]} * {parts[1]})"
    raise ValueError(f"cannot lower op {op!r}")


def _fmt_num(value):
    if float(value).is_integer():
        return str(int(value))
    return repr(value)


def lower_to_dsl(graph):
    """Emit one DSL kernel per graph output.

    Returns a list of DSL source strings. Fused nodes are inlined into
    the output expression; multi-consumer nodes become ``let`` bindings.
    Only single-output elementwise graphs over array inputs are
    supported — anything else raises ValueError.
    """
    if len(graph.outputs) != 1:
        raise ValueError("lowering supports exactly one output")
    fused = graph.fused
    full = graph
    out_node = full.node(graph.outputs[0])
    if out_node.op not in ELEMENTWISE_OPS:
        raise ValueError("output must be an elementwise op")
    inputs = [n for n in full.nodes if n.op == "input"]
    consts = [n for n in full.nodes if n.op == "const" and not n.folded]
    lets = {}
    # Render the output's expression directly: the output node itself
    # must not become a ``let`` (its name is the return array).
    parts = [_render(src, full, fused, lets) for src in out_node.inputs]
    expr = _combine(out_node.op, parts)
    params = [f"{n.name}: f32[N]" for n in inputs]
    params += [f"{n.name}: f32" for n in consts]
    lines = [
        f"kernel fused_{out_node.name}({', '.join(params)})"
        f" -> {out_node.name}: f32[N] {{"
    ]
    for name, body in lets.items():
        lines.append(f"    let {name} = {body};")
    lines.append(f"    {out_node.name}[i] = {expr};")
    lines.append("}")
    return ["\n".join(lines)]


def compile_graph(graph):
    """Fuse, fold, lower and compile a graph to OpenCL C.

    Returns a dict with the generated OpenCL source per kernel, the op
    count before/after fusion, and the number of fused nodes — the
    measured win of the graph passes.
    """
    from . import compile_kernel

    folded = fold_constants(graph)
    fused_graph, fused_count = fuse_elementwise(folded)
    sources = lower_to_dsl(fused_graph)
    kernels = []
    for source in sources:
        _, opencl = compile_kernel(source)
        kernels.append(opencl)
    return {
        "opencl": kernels,
        "dsl": sources,
        "ops_before": graph.op_count(),
        "ops_after": fused_graph.op_count(),
        "fused_nodes": fused_count,
    }
