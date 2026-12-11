import math

import pytest

from quantum_circuit_validator import (
    Circuit, apply_circuit, circuit_depth, equivalence_report,
    expectation_z, gate_counts, optimize, probabilities, validate_circuit)


def bell():
    return Circuit(2).add("H", 0).add("CNOT", 0, 1)


def test_bell_state_probabilities():
    probs = probabilities(apply_circuit(bell()))
    assert probs == pytest.approx([0.5, 0, 0, 0.5])


def test_ghz_state():
    c = Circuit(3).add("H", 0).add("CNOT", 0, 1).add("CNOT", 0, 2)
    assert probabilities(apply_circuit(c)) == pytest.approx(
        [0.5, 0, 0, 0, 0, 0, 0, 0.5])


def test_hadamard_superposition_and_z_expectation():
    state = apply_circuit(Circuit(1).add("H", 0))
    assert probabilities(state) == pytest.approx([0.5, 0.5])
    assert expectation_z(state, 1, 0) == pytest.approx(0.0)
    assert expectation_z(apply_circuit(Circuit(1)), 1, 0) == 1.0
    assert expectation_z(apply_circuit(Circuit(1).add("X", 0)), 1, 0) == -1.0


def test_ry_pi_flips_qubit():
    state = apply_circuit(Circuit(1).add("RY", 0, angle=math.pi))
    assert probabilities(state) == pytest.approx([0.0, 1.0])


def test_swap_exchanges_qubits():
    c = Circuit(2).add("X", 0).add("SWAP", 0, 1)
    assert probabilities(apply_circuit(c)) == pytest.approx([0, 1, 0, 0])


def test_cz_phase_only_on_11():
    c = Circuit(2).add("X", 0).add("X", 1).add("CZ", 0, 1)
    assert apply_circuit(c)[3] == pytest.approx(-1.0)


def test_norm_preserved_randomish_circuit():
    c = Circuit(3)
    for name, qs, ang in [("H", (0,), 0), ("RX", (1,), 0.7),
                          ("CNOT", (0, 2), 0), ("RZ", (2,), -1.2),
                          ("T", (1,), 0), ("CZ", (1, 2), 0)]:
        c.add(name, *qs, angle=ang)
    report = validate_circuit(c)
    assert report["norm"] == pytest.approx(1.0)
    assert report["probability_sum"] == pytest.approx(1.0)


def test_optimizer_cancels_and_merges():
    c = (Circuit(2).add("H", 0).add("H", 0)
         .add("RZ", 1, angle=0.3).add("RZ", 1, angle=0.4)
         .add("CNOT", 0, 1).add("CNOT", 0, 1))
    opt = optimize(c)
    assert len(opt.gates) == 1
    assert opt.gates[0].name == "RZ"
    assert opt.gates[0].angle == pytest.approx(0.7)


def test_optimizer_drops_full_turn_rotation():
    c = Circuit(1).add("RX", 0, angle=2 * math.pi).add("H", 0)
    assert [g.name for g in optimize(c).gates] == ["H"]


def test_optimized_circuit_proven_equivalent():
    c = (Circuit(3).add("H", 0).add("H", 0).add("H", 0)
         .add("CNOT", 0, 1).add("RY", 2, angle=0.5)
         .add("RY", 2, angle=0.25).add("X", 1).add("X", 1))
    report = equivalence_report(c, optimize(c))
    assert report["equivalent"] is True
    assert report["basis_states_checked"] == 8
    assert report["candidate_gates"] < report["original_gates"]


def test_non_equivalent_circuits_detected():
    report = equivalence_report(bell(), Circuit(2).add("H", 0))
    assert report["equivalent"] is False
    assert report["worst_basis_fidelity"] < 0.99


def test_gate_counts_and_depth():
    c = bell().add("H", 1)
    assert gate_counts(c) == {"H": 2, "CNOT": 1}
    assert circuit_depth(c) == 3
    parallel = Circuit(2).add("H", 0).add("H", 1)
    assert circuit_depth(parallel) == 1


def test_invalid_inputs_rejected():
    with pytest.raises(ValueError):
        Circuit(0)
    with pytest.raises(ValueError):
        Circuit(13)
    with pytest.raises(ValueError):
        Circuit(2).add("H", 2)
    with pytest.raises(ValueError):
        Circuit(2).add("NOPE", 0)
    with pytest.raises(ValueError):
        Circuit(2).add("CNOT", 1, 1)
    with pytest.raises(ValueError):
        apply_circuit(Circuit(1), initial=[2.0, 0.0])
