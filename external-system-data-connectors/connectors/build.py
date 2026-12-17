"""Gradle-style multi-project build graph: topological ordering, cycle
detection, a custom-plugin concept, content-hash build cache, and
packaging manifests for distributing connector artifacts.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field


@dataclass
class BuildProject:
    name: str
    version: str
    dependencies: list[str] = field(default_factory=list)
    plugins: list[str] = field(default_factory=list)


class BuildGraph:
    """Orders projects so dependencies always build first."""

    def __init__(self):
        self._projects: dict[str, BuildProject] = {}

    def add(self, project: BuildProject) -> None:
        self._projects[project.name] = project

    def order(self) -> list[str]:
        """Topological order; raises ValueError on a dependency cycle."""
        visited: dict[str, str] = {}  # name -> "visiting" | "done"
        result: list[str] = []

        def visit(name: str) -> None:
            state = visited.get(name)
            if state == "done":
                return
            if state == "visiting":
                raise ValueError(f"dependency cycle at {name!r}")
            if name not in self._projects:
                raise ValueError(f"unknown dependency {name!r}")
            visited[name] = "visiting"
            for dep in self._projects[name].dependencies:
                visit(dep)
            visited[name] = "done"
            result.append(name)

        for name in self._projects:
            visit(name)
        return result


class BuildCache:
    """Content-hash cache: unchanged inputs skip the rebuild."""

    def __init__(self):
        self._cache: dict[str, str] = {}

    @staticmethod
    def content_hash(files: dict[str, str]) -> str:
        blob = "".join(f"{path}\n{body}\n" for path, body in sorted(files.items()))
        return hashlib.sha256(blob.encode()).hexdigest()[:16]

    def is_cached(self, project: str, files: dict[str, str]) -> bool:
        return self._cache.get(project) == self.content_hash(files)

    def store(self, project: str, files: dict[str, str]) -> str:
        digest = self.content_hash(files)
        self._cache[project] = digest
        return digest


def package_manifest(project: BuildProject, content_hash: str) -> dict:
    """Distribution manifest for one built connector artifact."""
    return {
        "artifact": f"{project.name}-{project.version}.jar",
        "name": project.name,
        "version": project.version,
        "sha256": content_hash,
        "plugins": list(project.plugins),
        "dependencies": list(project.dependencies),
    }
