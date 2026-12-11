"""Statevector quantum circuit simulation, pure Python (stdlib only).

Qubit 0 is the most significant bit of the basis index, so basis state
|q0 q1 ...> maps to index sum(q_i * 2**(n-1-i)). Circuits are capped at
12 qubits: a statevector doubles per qubit, and this is a validation
tool, not a large-scale simulator.
"""
import cmath
import math
from dataclasses import dataclass, field

MAX_QUBITS = 12
_SINGLE = {"H", "X", "Y", "Z", "S", "T", "RX", "RY", "RZ"}
_TWO = {"CNOT", "CZ", "SWAP"}


@dataclass(frozen=True)
class Gate:
    name: str
    qubits: tuple
    angle: float = 0.0

    def __post_init__(self):
        name = self.name.upper()
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "qubits", tuple(self.qubits))
        if name in _SINGLE and len(self.qubits) != 1:
            raise ValueError(f"{name} takes exactly 1 qubit")
        if name in _TWO and len(self.qubits) != 2:
            raise ValueError(f"{name} takes exactly 2 qubits")
        if name not in _SINGLE | _TWO:
            raise ValueError(f"unknown gate {name!r}")
        if len(set(self.qubits)) != len(self.qubits):
            raise ValueError("gate qubits must be distinct")


@dataclass
class Circuit:
    n_qubits: int
    gates: list = field(default_factory=list)

    def __post_init__(self):
        if not 1 <= self.n_qubits <= MAX_QUBITS:
            raise ValueError(f"n_qubits must be 1..{MAX_QUBITS}")

    def add(self, name, *qubits, angle=0.0):
        for q in qubits:
            if not 0 <= q < self.n_qubits:
                raise ValueError(f"qubit {q} out of range")
        self.gates.append(Gate(name, tuple(qubits), angle))
        return self

    def copy(self):
        return Circuit(self.n_qubits, list(self.gates))


def _matrix(gate):
    s = 1 / math.sqrt(2)
    a = gate.angle
    table = {
        "H": [[s, s], [s, -s]],
        "X": [[0, 1], [1, 0]],
        "Y": [[0, -1j], [1j, 0]],
        "Z": [[1, 0], [0, -1]],
        "S": [[1, 0], [0, 1j]],
        "T": [[1, 0], [0, cmath.exp(1j * math.pi / 4)]],
        "RX": [[math.cos(a / 2), -1j * math.sin(a / 2)],
               [-1j * math.sin(a / 2), math.cos(a / 2)]],
        "RY": [[math.cos(a / 2), -math.sin(a / 2)],
               [math.sin(a / 2), math.cos(a / 2)]],
        "RZ": [[cmath.exp(-1j * a / 2), 0], [0, cmath.exp(1j * a / 2)]],
    }
    return table[gate.name]


def _bit(n, q):
    return 1 << (n - 1 - q)


def _apply_single(state, n, gate):
    m = _matrix(gate)
    step = _bit(n, gate.qubits[0])
    for i in range(len(state)):
        if not i & step:
            j = i | step
            a, b = state[i], state[j]
            state[i] = m[0][0] * a + m[0][1] * b
            state[j] = m[1][0] * a + m[1][1] * b


def _apply_two(state, n, gate):
    if gate.name == "SWAP":
        ba, bb = _bit(n, gate.qubits[0]), _bit(n, gate.qubits[1])
        for i in range(len(state)):
            if i & ba and not i & bb:
                j = (i & ~ba) | bb
                state[i], state[j] = state[j], state[i]
        return
    bc, bt = _bit(n, gate.qubits[0]), _bit(n, gate.qubits[1])
    for i in range(len(state)):
        if gate.name == "CZ" and i & bc and i & bt:
            state[i] = -state[i]
        elif gate.name == "CNOT" and i & bc and not i & bt:
            j = i | bt
            state[i], state[j] = state[j], state[i]


def apply_circuit(circuit, initial=None):
    """Run the circuit; return the final statevector (list of complex)."""
    size = 1 << circuit.n_qubits
    if initial is None:
        state = [0j] * size
        state[0] = 1.0 + 0j
    else:
        if len(initial) != size:
            raise ValueError("initial state has wrong length")
        norm = math.sqrt(sum(abs(x) ** 2 for x in initial))
        if abs(norm - 1.0) > 1e-9:
            raise ValueError("initial state is not normalized")
        state = [complex(x) for x in initial]
    for gate in circuit.gates:
        if gate.name in _TWO:
            _apply_two(state, circuit.n_qubits, gate)
        else:
            _apply_single(state, circuit.n_qubits, gate)
    return state


def probabilities(state):
    return [abs(x) ** 2 for x in state]


def expectation_z(state, n_qubits, qubit):
    """<Z> on one qubit: P(bit=0) - P(bit=1), in [-1, 1]."""
    step = _bit(n_qubits, qubit)
    return sum((abs(x) ** 2) * (-1 if i & step else 1)
               for i, x in enumerate(state))
