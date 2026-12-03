"""Performance test content for graphics validation.

Generates synthetic graphics workloads (scenes) that stand in for the
performance test content a validation engineer delivers: each workload
describes one frame's worth of work — triangle counts, fragment (shader)
work, and memory traffic — at a chosen complexity level, plus the
environment profiles (integrated / discrete / data center) the content
is measured against.

All data is synthetic and seeded. Nothing here measures real hardware:
the cost model in ``measurement.py`` is a transparent, checkable stand-in
for a GPU, so a wrong assumption shows up as a number anyone can recompute.
"""

from dataclasses import dataclass

# Workload shapes: triangles per frame, fragments per frame, ALU ops per
# fragment, and bytes of memory traffic per frame.
COMPLEXITY = {
    "light": {"triangles": 12_000, "fragments": 400_000, "alu_per_fragment": 18, "bytes": 4_000_000},
    "medium": {"triangles": 60_000, "fragments": 1_600_000, "alu_per_fragment": 42, "bytes": 18_000_000},
    "heavy": {"triangles": 240_000, "fragments": 5_200_000, "alu_per_fragment": 96, "bytes": 64_000_000},
    "stress": {"triangles": 900_000, "fragments": 16_000_000, "alu_per_fragment": 180, "bytes": 210_000_000},
}

# Environment profiles: vertex throughput (triangles/s), fragment
# throughput (ALU ops/s), memory bandwidth (GB/s).
ENVIRONMENTS = {
    "integrated": {"vertex_rate": 90_000_000, "fragment_rate": 1_200_000_000, "bandwidth_gbs": 34.0,
                   "label": "Integrated graphics"},
    "discrete": {"vertex_rate": 420_000_000, "fragment_rate": 6_500_000_000, "bandwidth_gbs": 448.0,
                 "label": "Discrete graphics"},
    "datacenter": {"vertex_rate": 900_000_000, "fragment_rate": 18_000_000_000, "bandwidth_gbs": 1600.0,
                   "label": "Data center AI graphics"},
}

# Fixed per-frame setup cost (ms): command submission, state setup.
SETUP_OVERHEAD_MS = 0.35


@dataclass(frozen=True)
class Workload:
    """One piece of performance test content: a named scene at a complexity."""

    name: str
    complexity: str
    triangles: int
    fragments: int
    alu_per_fragment: int
    bytes: int

    @property
    def alu_ops(self):
        return self.fragments * self.alu_per_fragment


def make_workload(name, complexity):
    """Build a workload from a named complexity level."""
    if complexity not in COMPLEXITY:
        raise ValueError("unknown complexity %r (expected one of %s)"
                         % (complexity, sorted(COMPLEXITY)))
    spec = COMPLEXITY[complexity]
    return Workload(name=name, complexity=complexity, triangles=spec["triangles"],
                    fragments=spec["fragments"], alu_per_fragment=spec["alu_per_fragment"],
                    bytes=spec["bytes"])


def make_suite():
    """The standard test-content suite: one workload per complexity level."""
    return [make_workload("scene-%s" % level, level) for level in
            ("light", "medium", "heavy", "stress")]


def environment(name):
    """Return the profile dict for an environment name."""
    if name not in ENVIRONMENTS:
        raise ValueError("unknown environment %r (expected one of %s)"
                         % (name, sorted(ENVIRONMENTS)))
    return dict(ENVIRONMENTS[name])
