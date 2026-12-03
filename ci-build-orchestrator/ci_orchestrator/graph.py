"""Build dependency graph for CI steps."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class BuildStep:
    name: str
    command: str
    deps: list = field(default_factory=list)
    duration_s: float = 60.0
    cpu: int = 1
    kind: str = "build"  # build | test | lint | package
    priority: int = 0
    cacheable: bool = True


class BuildGraph:
    """A DAG of CI steps with deterministic topological ordering."""

    def __init__(self):
        self.steps: dict = {}

    def add(self, step: BuildStep):
        if step.name in self.steps:
            raise ValueError(f"duplicate step {step.name}")
        self.steps[step.name] = step

    def order(self):
        """Topological order (Kahn's algorithm, alphabetical tie-break)."""
        indeg = {n: 0 for n in self.steps}
        children = {n: [] for n in self.steps}
        for n, s in self.steps.items():
            for d in s.deps:
                if d not in self.steps:
                    raise ValueError(f"{n} depends on unknown step {d}")
                indeg[n] += 1
                children[d].append(n)
        ready = sorted([n for n, d in indeg.items() if d == 0])
        out = []
        while ready:
            n = ready.pop(0)
            out.append(n)
            for c in sorted(children[n]):
                indeg[c] -= 1
                if indeg[c] == 0:
                    ready.append(c)
            ready.sort()
        if len(out) != len(self.steps):
            raise ValueError("cycle detected in build graph")
        return out

    def ready(self, done: set):
        """Steps whose dependencies are all done and which are not done."""
        return sorted(
            n
            for n, s in self.steps.items()
            if n not in done and all(d in done for d in s.deps)
        )
