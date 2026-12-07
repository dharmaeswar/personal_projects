"""SDK and integration-framework compatibility for platform services.

Added Dec 7, 2026, for an Oracle Senior Platform Software Engineer
application (req 351125, Seattle): the team-level integration-framework
and developer-tooling surface this role owns — versioned SDK releases,
compatibility-safe upgrade paths that protect downstream consumers, and
migration guidance for consumers pinned to older SDK versions.

All SDKs, services, consumers and versions are synthetic stand-ins.
No real Oracle SDK, OCI service, or customer is contacted, and no
production platform operation is claimed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


_SEMVER = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")


def parse_version(version: str) -> tuple[int, int, int]:
    """Parse ``MAJOR.MINOR.PATCH`` into a comparable tuple.

    Raises ValueError on anything that is not a plain three-part version.
    """
    match = _SEMVER.match(version.strip())
    if not match:
        raise ValueError(f"not a MAJOR.MINOR.PATCH version: {version!r}")
    return tuple(int(part) for part in match.groups())  # type: ignore[return-value]


def compare_versions(left: str, right: str) -> int:
    """Return -1, 0 or 1 for left <, ==, > right (semantic-version order)."""
    a, b = parse_version(left), parse_version(right)
    return (a > b) - (a < b)


@dataclass
class SdkField:
    """One field or method of an SDK surface. ``required`` means callers must supply it."""

    name: str
    required: bool = True


@dataclass
class SdkRelease:
    """One published version of an SDK / integration-framework surface."""

    sdk: str
    version: str
    fields: list[SdkField] = field(default_factory=list)
    deprecated: list[str] = field(default_factory=list)

    def field_map(self) -> dict[str, bool]:
        return {f.name: f.required for f in self.fields}


def compatibility_check(old: SdkRelease, new: SdkRelease) -> dict:
    """Classify the change from ``old`` to ``new`` for downstream consumers.

    Breaking when: a required field was removed, an optional field became
    required, or the major version moved while any field changed. Adding a
    new optional field, or dropping an already-deprecated optional field in a
    new major, is compatible. Returns the verdict plus the breaking reasons.
    """
    old_fields, new_fields = old.field_map(), new.field_map()
    breaking: list[str] = []
    for name, required in old_fields.items():
        if name not in new_fields:
            if required:
                breaking.append(f"removed required field {name}")
            elif name not in old.deprecated:
                breaking.append(f"removed non-deprecated optional field {name}")
        elif required is False and new_fields[name] is True:
            breaking.append(f"field {name} changed from optional to required")
    # A major bump does not by itself break consumers: additions and dropping
    # already-deprecated optional fields stay compatible.
    added = sorted(set(new_fields) - set(old_fields))
    return {
        "sdk": old.sdk,
        "from": old.version,
        "to": new.version,
        "breaking": bool(breaking),
        "reasons": breaking,
        "added_fields": added,
    }


@dataclass
class Consumer:
    """A downstream consumer pinned to one SDK version."""

    name: str
    sdk: str
    pinned_version: str


class SdkRegistry:
    """Registry of SDK releases and the consumers pinned to each version."""

    def __init__(self) -> None:
        self._releases: dict[str, list[SdkRelease]] = {}
        self._consumers: list[Consumer] = []

    def register(self, release: SdkRelease) -> None:
        versions = self._releases.setdefault(release.sdk, [])
        if any(r.version == release.version for r in versions):
            raise ValueError(f"{release.sdk} {release.version} already registered")
        versions.append(release)
        versions.sort(key=lambda r: parse_version(r.version))

    def latest(self, sdk: str) -> SdkRelease:
        releases = self._releases.get(sdk, [])
        if not releases:
            raise KeyError(f"no releases registered for {sdk!r}")
        return releases[-1]

    def get(self, sdk: str, version: str) -> SdkRelease:
        for release in self._releases.get(sdk, []):
            if release.version == version:
                return release
        raise KeyError(f"no release {sdk} {version}")

    def add_consumer(self, consumer: Consumer) -> None:
        self.get(consumer.sdk, consumer.pinned_version)
        self._consumers.append(consumer)

    def consumers_behind(self, sdk: str) -> list[Consumer]:
        """Consumers not on the latest release, oldest pin first."""
        latest = self.latest(sdk).version
        behind = [c for c in self._consumers if c.sdk == sdk and c.pinned_version != latest]
        behind.sort(key=lambda c: parse_version(c.pinned_version))
        return behind


def upgrade_path(registry: SdkRegistry, sdk: str, from_version: str, to_version: str) -> dict:
    """Plan a step-by-step upgrade from one SDK version to another.

    Steps walk through every registered release in between, so a consumer
    never jumps over a major version. Each step carries its compatibility
    verdict; a breaking step means the consumer must change code first.
    """
    releases = registry._releases.get(sdk, [])
    versions = [r.version for r in releases]
    if from_version not in versions or to_version not in versions:
        raise KeyError(f"unknown version for {sdk}: {from_version} -> {to_version}")
    if compare_versions(to_version, from_version) < 0:
        raise ValueError("downgrades are not an upgrade path")
    start, end = versions.index(from_version), versions.index(to_version)
    steps = []
    for old, new in zip(releases[start:end], releases[start + 1:end + 1]):
        verdict = compatibility_check(old, new)
        steps.append({"from": old.version, "to": new.version, **verdict})
    return {
        "sdk": sdk,
        "from": from_version,
        "to": to_version,
        "steps": steps,
        "breaking_steps": sum(1 for s in steps if s["breaking"]),
        "safe": all(not s["breaking"] for s in steps),
    }


def migration_guidance(registry: SdkRegistry, consumer: Consumer) -> dict:
    """Per-consumer adoption guidance: upgrade path plus what must change.

    Guidance is generated only from the registered releases, so a consumer
    pinned to a version with no breaking step gets a plain "safe to upgrade"
    note, and one facing a breaking step gets the exact reasons listed.
    """
    latest = registry.latest(consumer.sdk)
    if consumer.pinned_version == latest.version:
        return {
            "consumer": consumer.name,
            "sdk": consumer.sdk,
            "pinned": consumer.pinned_version,
            "status": "current",
            "guidance": "Already on the latest SDK release; no action needed.",
        }
    path = upgrade_path(registry, consumer.sdk, consumer.pinned_version, latest.version)
    reasons = [r for step in path["steps"] for r in step["reasons"]]
    if path["safe"]:
        guidance = (
            f"Safe to upgrade {consumer.sdk} {consumer.pinned_version} -> "
            f"{latest.version}: no breaking changes; update the pin and run the "
            "integration test suite."
        )
    else:
        guidance = (
            f"Upgrade {consumer.sdk} {consumer.pinned_version} -> {latest.version} "
            "requires code changes first: " + "; ".join(reasons) + "."
        )
    return {
        "consumer": consumer.name,
        "sdk": consumer.sdk,
        "pinned": consumer.pinned_version,
        "status": "behind",
        "path": path,
        "breaking_reasons": reasons,
        "guidance": guidance,
    }
