"""Demo: Bell + GHZ states, then optimize a padded circuit and prove
the optimized version equivalent on every basis input."""
import json
import math

from quantum_circuit_validator import (
    Circuit, equivalence_report, optimize, validate_circuit)


def bell():
    c = Circuit(2)
    return c.add("H", 0).add("CNOT", 0, 1)


def ghz(n=4):
    c = Circuit(n).add("H", 0)
    for q in range(1, n):
        c.add("CNOT", 0, q)
    return c


def padded():
    c = Circuit(3)
    (c.add("H", 0).add("H", 0)                 # cancels
      .add("RZ", 1, angle=0.3).add("RZ", 1, angle=0.4)   # merges to 0.7
      .add("X", 2).add("X", 2)                 # cancels
      .add("H", 0).add("CNOT", 0, 1).add("CNOT", 1, 2)
      .add("RY", 2, angle=math.pi / 3).add("RY", 2, angle=-math.pi / 3))
    return c


if __name__ == "__main__":
    print("Bell:", json.dumps(validate_circuit(bell()), indent=2))
    print("GHZ-4 top outcomes:",
          validate_circuit(ghz())["top_outcomes"])
    original, opt = padded(), optimize(padded())
    print(f"Padded circuit: {len(original.gates)} gates -> "
          f"{len(opt.gates)} gates after optimization")
    print("Equivalence:", json.dumps(
        equivalence_report(original, opt), indent=2))
