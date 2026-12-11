"""Peephole circuit optimization with exact, checkable rewrites only.

Rules (each preserves the unitary exactly, up to global phase for RZ):
- cancel adjacent identical self-inverse gates (H, X, Y, Z, CNOT, CZ, SWAP)
- merge adjacent same-axis rotations on one qubit (RX/RY/RZ angles add)
- drop rotations whose angle is 0 mod 2*pi
Passes repeat until no rule fires. Equivalence is proven separately in
validate.equivalence_report, never assumed from the rewrite rules.
"""
import math
from collections import Counter

from .circuit import Circuit, Gate

_SELF_INVERSE = {"H", "X", "Y", "Z", "CNOT", "CZ", "SWAP"}
_ROTATIONS = {"RX", "RY", "RZ"}


def _one_pass(gates):
    out, changed, i = [], False, 0
    while i < len(gates):
        g = gates[i]
        nxt = gates[i + 1] if i + 1 < len(gates) else None
        if g.name in _ROTATIONS and abs(g.angle % (2 * math.pi)) < 1e-12:
            changed, i = True, i + 1
            continue
        if nxt is not None and g.name == nxt.name and g.qubits == nxt.qubits:
            if g.name in _SELF_INVERSE:
                changed, i = True, i + 2
                continue
            if g.name in _ROTATIONS:
                out.append(Gate(g.name, g.qubits, g.angle + nxt.angle))
                changed, i = True, i + 2
                continue
        out.append(g)
        i += 1
    return out, changed


def optimize(circuit):
    gates = list(circuit.gates)
    while True:
        gates, changed = _one_pass(gates)
        if not changed:
            return Circuit(circuit.n_qubits, gates)


def gate_counts(circuit):
    return dict(Counter(g.name for g in circuit.gates))


def circuit_depth(circuit):
    """Longest chain of gates touching a common qubit (ASAP layering)."""
    ready_at = [0] * circuit.n_qubits
    for g in circuit.gates:
        layer = max(ready_at[q] for q in g.qubits) + 1
        for q in g.qubits:
            ready_at[q] = layer
    return max(ready_at, default=0)
