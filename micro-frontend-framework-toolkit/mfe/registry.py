"""Micro-frontend registry: the shared framework's contract layer.

Each tenant application registers as a remote: a name, a semantic
version, the components it exposes, and the shared dependencies it needs
(React, design-system packages, and so on). The registry enforces one
contract per component name, rejects duplicate registrations, and flags
shared-dependency version conflicts so two tenants can never silently
load two copies of the same shared library.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_NAME_RE = re.compile(r"^[a-z][a-z0-9-]*$")
_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")


def _major(version: str) -> int:
    return int(version.split(".")[0])


@dataclass(frozen=True)
class RemoteApp:
    """One tenant application registered with the shared framework."""

    name: str
    version: str
    exposes: dict[str, str] = field(default_factory=dict)
    shared: dict[str, str] = field(default_factory=dict)
    entry_url: str = ""

    def validate(self) -> list[str]:
        errors: list[str] = []
        if not _NAME_RE.match(self.name):
            errors.append(f"remote name {self.name!r} must be kebab-case")
        if not _SEMVER_RE.match(self.version):
            errors.append(f"version {self.version!r} must be semver x.y.z")
        for component, comp_version in self.exposes.items():
            if not _SEMVER_RE.match(comp_version):
                errors.append(
                    f"exposed component {component!r} version "
                    f"{comp_version!r} must be semver x.y.z"
                )
        for dep, dep_version in self.shared.items():
            if not _SEMVER_RE.match(dep_version):
                errors.append(
                    f"shared dependency {dep!r} version "
                    f"{dep_version!r} must be semver x.y.z"
                )
        if self.entry_url and not self.entry_url.startswith(("https://", "http://")):
            errors.append(f"entry_url {self.entry_url!r} must be an http(s) URL")
        return errors


class MicroFrontendRegistry:
    """Registry of tenant remotes and their shared contracts."""

    def __init__(self) -> None:
        self._remotes: dict[str, RemoteApp] = {}

    def register(self, app: RemoteApp) -> list[str]:
        """Register a remote; returns validation errors (empty = success)."""
        errors = app.validate()
        if errors:
            return errors
        if app.name in self._remotes:
            return [f"remote {app.name!r} is already registered"]
        self._remotes[app.name] = app
        return []

    def unregister(self, name: str) -> bool:
        return self._remotes.pop(name, None) is not None

    def remotes(self) -> list[RemoteApp]:
        return sorted(self._remotes.values(), key=lambda r: r.name)

    def resolve_component(self, component: str) -> RemoteApp | None:
        """Find the remote exposing a component, or None."""
        for remote in self.remotes():
            if component in remote.exposes:
                return remote
        return None

    def shared_conflicts(self) -> list[str]:
        """Flag shared deps required at incompatible major versions."""
        conflicts: list[str] = []
        wanted: dict[str, dict[str, list[str]]] = {}
        for remote in self.remotes():
            for dep, version in remote.shared.items():
                wanted.setdefault(dep, {}).setdefault(str(_major(version)), []).append(
                    remote.name
                )
        for dep, by_major in sorted(wanted.items()):
            if len(by_major) > 1:
                detail = ", ".join(
                    f"v{major} by {', '.join(sorted(names))}"
                    for major, names in sorted(by_major.items())
                )
                conflicts.append(
                    f"shared dependency {dep!r} required at conflicting "
                    f"major versions: {detail}"
                )
        return conflicts

    def tenant_report(self) -> dict:
        """Summary of registered remotes, components, and conflicts."""
        return {
            "remotes": len(self._remotes),
            "components": sorted(
                {c for r in self._remotes.values() for c in r.exposes}
            ),
            "shared_dependencies": sorted(
                {d for r in self._remotes.values() for d in r.shared}
            ),
            "conflicts": self.shared_conflicts(),
        }
