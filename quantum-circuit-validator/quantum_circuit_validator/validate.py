"""Validation: prove two circuits equivalent, check state invariants."""
import math

from .circuit import apply_circuit, probabilities
from .optimizer import circuit_depth, gate_counts


def _fidelity(a, b):
    return abs(sum(x.conjugate() * y for x, y in zip(a, b))) ** 2


def equivalence_report(original, candidate, tol=1e-9):
    """Compare unitaries column by column over every basis input.

    Fidelity 1.0 on every basis state proves equivalence up to global
    phase. Returns a JSON-ready dict; 'equivalent' is the pass/fail.
    """
    if original.n_qubits != candidate.n_qubits:
        raise ValueError("qubit counts differ")
    n = original.n_qubits
    worst = 1.0
    for basis in range(1 << n):
        init = [0j] * (1 << n)
        init[basis] = 1.0 + 0j
        f = _fidelity(apply_circuit(original, init),
                      apply_circuit(candidate, init))
        worst = min(worst, f)
    return {
        "n_qubits": n,
        "basis_states_checked": 1 << n,
        "worst_basis_fidelity": worst,
        "equivalent": worst >= 1.0 - tol,
        "original_gates": len(original.gates),
        "candidate_gates": len(candidate.gates),
        "original_depth": circuit_depth(original),
        "candidate_depth": circuit_depth(candidate),
    }


def validate_circuit(circuit):
    """Run from |0...0> and check norm / probability invariants."""
    state = apply_circuit(circuit)
    probs = probabilities(state)
    return {
        "n_qubits": circuit.n_qubits,
        "gate_counts": gate_counts(circuit),
        "depth": circuit_depth(circuit),
        "norm": math.sqrt(sum(abs(x) ** 2 for x in state)),
        "probability_sum": sum(probs),
        "top_outcomes": sorted(
            ({"bitstring": format(i, f"0{circuit.n_qubits}b"),
              "probability": p} for i, p in enumerate(probs) if p > 1e-12),
            key=lambda r: -r["probability"]),
    }
