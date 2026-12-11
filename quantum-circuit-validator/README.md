# Quantum Circuit Validator

A small, pure-Python (stdlib-only) quantum software toolkit: a
statevector circuit simulator, a peephole gate optimizer, and a
validator that **proves** an optimized circuit equivalent to the
original on every basis input instead of assuming the rewrites are safe.

Built for the Intel Quantum Software Engineer role (JR0289979): the JD's
minimum is software development with C/C++, data structures and
algorithms, debugging and optimization; quantum computing software is
preferred only. This project is hands-on quantum-circuit software at
small scale — it is not production quantum tooling, has no hardware
backend, and does not claim professional quantum-computing experience.

## What it does

1. **Simulator** (`quantum_circuit_validator/circuit.py`) — statevector
   simulation for 1–12 qubits. Gates: H, X, Y, Z, S, T, RX, RY, RZ,
   CNOT, CZ, SWAP. Qubit 0 is the most significant bit. Input states are
   checked for correct length and normalization; invalid gates, qubit
   indices and duplicate qubits are rejected with clear errors.
2. **Optimizer** (`optimizer.py`) — exact peephole rewrites, repeated to
   a fixed point: cancel adjacent identical self-inverse gates
   (H/X/Y/Z/CNOT/CZ/SWAP), merge adjacent same-axis rotations, drop
   full-turn rotations. Also reports gate counts and circuit depth
   (ASAP layering over shared qubits).
3. **Validator** (`validate.py`) — `equivalence_report` compares two
   circuits column by column over all 2^n basis inputs and reports the
   worst-basis fidelity, gate counts and depths before/after, with a
   pass/fail `equivalent` flag. `validate_circuit` checks norm and
   probability-sum invariants and lists the top measurement outcomes.

## Run it

```bash
python3 run_demo.py            # Bell + GHZ-4, optimize a padded circuit, prove equivalence
python3 -m pytest tests/ -q    # 13 tests
```

Demo result: the padded 11-gate circuit optimizes to 4 gates, and the
equivalence report confirms worst-basis fidelity 1.0 over all 8 basis
inputs of the 3-qubit circuit.

## What this is not

- No quantum hardware backend, no noise model, no error correction, no
  Qiskit/Cirq integration, and no C/C++ implementation — pure Python.
- Statevector simulation is exponential: capped at 12 qubits by design.
- The optimizer is peephole-only (adjacent gates); it does not commute
  gates past each other or resynthesize unitaries.
