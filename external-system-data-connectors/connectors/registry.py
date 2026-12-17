"""Versioned connector registry with compatibility checks and retirement.

Mirrors a connector monorepo: every connector is registered with a
semantic version, the registry resolves the newest version compatible
with a requested major version, and old versions are deprecated and
then retired so customers are never silently broken.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field


def _parse_version(version: str) -> tuple[int, int, int]:
    parts = version.split(".")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        raise ValueError(f"version must be MAJOR.MINOR.PATCH, got {version!r}")
    return tuple(int(p) for p in parts)  # type: ignore[return-value]


@dataclass
class RegisteredConnector:
    name: str
    version: str
    kind: str
    artifact: str
    deprecated: bool = False
    retired: bool = False

    @property
    def major(self) -> int:
        return _parse_version(self.version)[0]

    def checksum(self) -> str:
        digest = hashlib.sha256(
            f"{self.name}@{self.version}:{self.artifact}".encode()
        ).hexdigest()
        return digest[:16]


class RegistryError(Exception):
    pass


class ConnectorRegistry:
    """Holds every released connector version and resolves lookups."""

    def __init__(self):
        self._entries: dict[str, list[RegisteredConnector]] = {}

    def register(self, entry: RegisteredConnector) -> None:
        _parse_version(entry.version)
        versions = self._entries.setdefault(entry.name, [])
        if any(e.version == entry.version for e in versions):
            raise RegistryError(
                f"{entry.name}@{entry.version} is already registered"
            )
        versions.append(entry)
        versions.sort(key=lambda e: _parse_version(e.version))

    def get(self, name: str, major: int | None = None) -> RegisteredConnector:
        """Newest non-retired version; optionally pinned to a major version."""
        versions = [e for e in self._entries.get(name, []) if not e.retired]
        if major is not None:
            versions = [e for e in versions if e.major == major]
        if not versions:
            raise RegistryError(
                f"no live version of {name!r}"
                + (f" for major {major}" if major is not None else "")
            )
        return versions[-1]

    def deprecate(self, name: str, version: str) -> None:
        for entry in self._entries.get(name, []):
            if entry.version == version:
                entry.deprecated = True
                return
        raise RegistryError(f"{name}@{version} is not registered")

    def retire(self, name: str, version: str) -> None:
        """Retire only after deprecation, so no live user is cut off."""
        for entry in self._entries.get(name, []):
            if entry.version == version:
                if not entry.deprecated:
                    raise RegistryError(
                        f"{name}@{version} must be deprecated before retiring"
                    )
                entry.retired = True
                return
        raise RegistryError(f"{name}@{version} is not registered")

    def list_active(self) -> list[RegisteredConnector]:
        active = [
            e for versions in self._entries.values() for e in versions
            if not e.retired
        ]
        return sorted(active, key=lambda e: (e.name, _parse_version(e.version)))

    def distribution_manifest(self) -> dict:
        """Monorepo distribution manifest: what ships, where, and its hash."""
        return {
            "connectors": [
                {
                    "name": e.name,
                    "version": e.version,
                    "kind": e.kind,
                    "artifact": e.artifact,
                    "sha256": e.checksum(),
                    "deprecated": e.deprecated,
                }
                for e in self.list_active()
            ]
        }
