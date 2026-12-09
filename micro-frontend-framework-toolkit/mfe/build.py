"""Build simulator: bundle graph, chunking, budgets, hot reload.

Models what the shared framework's build tooling does: resolve a module
graph into a deterministic load order, split it into chunks (one entry
chunk plus one vendor chunk per shared dependency), enforce an initial
bundle-size budget, and estimate hot-reload time when a developer edits
a module. The numbers are a MODEL of build behaviour — deterministic
formulas over the graph, not measurements from a real bundler run.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Hot-reload model constants (documented assumptions, not measurements).
RELOAD_BASE_MS = 40
RELOAD_PER_MODULE_MS = 8
RELOAD_PER_KB_MS = 2


@dataclass
class Module:
    name: str
    size_kb: int
    imports: list[str] = field(default_factory=list)
    shared: bool = False  # True when the module comes from a shared dep


class ModuleGraph:
    """A module dependency graph with cycle detection and load order."""

    def __init__(self, modules: list[Module]) -> None:
        self.modules: dict[str, Module] = {m.name: m for m in modules}

    def errors(self) -> list[str]:
        errors: list[str] = []
        for module in self.modules.values():
            if module.size_kb < 0:
                errors.append(f"module {module.name!r} has negative size")
            for dep in module.imports:
                if dep not in self.modules:
                    errors.append(
                        f"module {module.name!r} imports missing module {dep!r}"
                    )
        return errors + self._cycle_errors()

    def _cycle_errors(self) -> list[str]:
        visiting: set[str] = set()
        visited: set[str] = set()
        cycles: list[str] = []

        def visit(name: str, path: list[str]) -> None:
            if name in visited:
                return
            if name in visiting:
                cycles.append(" -> ".join(path + [name]))
                return
            visiting.add(name)
            for dep in self.modules[name].imports:
                if dep in self.modules:
                    visit(dep, path + [name])
            visiting.discard(name)
            visited.add(name)

        for name in self.modules:
            visit(name, [])
        return [f"import cycle: {c}" for c in cycles]

    def load_order(self, entry: str) -> list[str]:
        """Dependencies-first order for the entry module (topological)."""
        order: list[str] = []
        seen: set[str] = set()

        def visit(name: str) -> None:
            if name in seen or name not in self.modules:
                return
            seen.add(name)
            for dep in self.modules[name].imports:
                visit(dep)
            order.append(name)

        visit(entry)
        return order

    def importers(self, name: str) -> list[str]:
        return sorted(
            m.name for m in self.modules.values() if name in m.imports
        )

    def affected_by_change(self, name: str) -> list[str]:
        """The changed module plus every module that transitively imports it."""
        affected: set[str] = {name}
        frontier = [name]
        while frontier:
            current = frontier.pop()
            for importer in self.importers(current):
                if importer not in affected:
                    affected.add(importer)
                    frontier.append(importer)
        return sorted(affected)


@dataclass
class BuildResult:
    chunks: dict[str, list[str]]
    chunk_sizes_kb: dict[str, int]
    initial_kb: int
    budget_kb: int
    errors: list[str]

    @property
    def within_budget(self) -> bool:
        return self.initial_kb <= self.budget_kb and not self.errors


class BuildSimulator:
    """Split a module graph into chunks and check the size budget."""

    def __init__(self, budget_kb: int = 250) -> None:
        self.budget_kb = budget_kb

    def build(self, graph: ModuleGraph, entry: str) -> BuildResult:
        errors = graph.errors()
        order = graph.load_order(entry) if entry in graph.modules else []
        if entry not in graph.modules:
            errors.append(f"entry module {entry!r} not in graph")
        chunks: dict[str, list[str]] = {"app": [], "vendor": []}
        for name in order:
            module = graph.modules[name]
            chunks["vendor" if module.shared else "app"].append(name)
        sizes = {
            chunk: sum(graph.modules[n].size_kb for n in names)
            for chunk, names in chunks.items()
        }
        return BuildResult(
            chunks=chunks,
            chunk_sizes_kb=sizes,
            initial_kb=sizes["app"] + sizes["vendor"],
            budget_kb=self.budget_kb,
            errors=errors,
        )

    def hot_reload_ms(self, graph: ModuleGraph, changed: str) -> int:
        """Estimated hot-reload time for one edit (model, not measured)."""
        if changed not in graph.modules:
            raise KeyError(f"module {changed!r} not in graph")
        affected = graph.affected_by_change(changed)
        size = sum(graph.modules[n].size_kb for n in affected)
        return (
            RELOAD_BASE_MS
            + RELOAD_PER_MODULE_MS * len(affected)
            + RELOAD_PER_KB_MS * size
        )
