"""Edge data-collection model for AV fleet recording (synthetic).

Models the vehicle-side capture decisions behind fleet data collection:
trigger-based scenario selection, privacy-zone redaction, package
manifests with checksums, and a bandwidth-aware offload queue with
retry accounting. Plain Python model of the collection logic only --
no embedded, QNX, RTOS, or vehicle-bus code, and no real driving data.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Frame:
    sensor: str
    ts_ms: int
    size_bytes: int
    lat: float
    lon: float
    tags: tuple = ()


@dataclass(frozen=True)
class PrivacyZone:
    lat: float
    lon: float
    radius_deg: float

    def contains(self, frame: Frame) -> bool:
        return ((frame.lat - self.lat) ** 2 + (frame.lon - self.lon) ** 2) ** 0.5 <= self.radius_deg


@dataclass
class TriggerPolicy:
    """Keep frames around interesting events; drop routine driving."""

    interesting_tags: frozenset = frozenset({"hard_brake", "near_miss", "disengagement", "rare_object"})
    pre_ms: int = 5_000
    post_ms: int = 10_000

    def select(self, frames):
        events = [f.ts_ms for f in frames if self.interesting_tags & set(f.tags)]
        kept, dropped = [], 0
        for f in frames:
            if any(e - self.pre_ms <= f.ts_ms <= e + self.post_ms for e in events):
                kept.append(f)
            else:
                dropped += 1
        return kept, dropped


def redact(frames, zones):
    """Drop frames inside privacy zones; return (kept, redacted_count)."""
    kept = [f for f in frames if not any(z.contains(f) for z in zones)]
    return kept, len(frames) - len(kept)


@dataclass
class Package:
    package_id: str
    frames: list
    checksum: str = ""
    attempts: int = 0
    delivered: bool = False

    @property
    def size_bytes(self):
        return sum(f.size_bytes for f in self.frames)

    def seal(self):
        h = hashlib.sha256()
        for f in sorted(self.frames, key=lambda x: (x.ts_ms, x.sensor)):
            h.update(f"{f.sensor}|{f.ts_ms}|{f.size_bytes}".encode())
        self.checksum = h.hexdigest()
        return self.checksum

    def verify(self, checksum):
        return bool(self.checksum) and checksum == self.checksum


def build_packages(frames, max_bytes, prefix="pkg"):
    """Split frames into size-bounded packages, each sealed."""
    packages, current, size = [], [], 0
    for f in sorted(frames, key=lambda x: x.ts_ms):
        if current and size + f.size_bytes > max_bytes:
            packages.append(Package(f"{prefix}-{len(packages)}", current))
            current, size = [], 0
        current.append(f)
        size += f.size_bytes
    if current:
        packages.append(Package(f"{prefix}-{len(packages)}", current))
    for p in packages:
        p.seal()
    return packages


@dataclass
class OffloadQueue:
    """Bandwidth-budgeted offload with retry and loss accounting."""

    budget_bytes_per_round: int
    max_attempts: int = 3
    pending: list = field(default_factory=list)
    delivered_bytes: int = 0
    lost: list = field(default_factory=list)

    def enqueue(self, packages):
        self.pending.extend(packages)

    def run_round(self, fail_ids=frozenset()):
        """Attempt delivery within budget; failures retry next round."""
        budget = self.budget_bytes_per_round
        still = []
        for p in self.pending:
            if p.size_bytes > budget:
                still.append(p)
                continue
            budget -= p.size_bytes
            p.attempts += 1
            if p.package_id in fail_ids and p.attempts < self.max_attempts:
                still.append(p)
            elif p.package_id in fail_ids:
                self.lost.append(p)
            else:
                p.delivered = True
                self.delivered_bytes += p.size_bytes
        self.pending = still
        return {"pending": len(self.pending), "lost": len(self.lost),
                "delivered_bytes": self.delivered_bytes}


def collection_report(frames, policy, zones, max_bytes):
    kept, dropped = policy.select(frames)
    kept, redacted = redact(kept, zones)
    packages = build_packages(kept, max_bytes)
    return {
        "input_frames": len(frames),
        "kept_frames": len(kept),
        "dropped_routine": dropped,
        "redacted_privacy": redacted,
        "packages": len(packages),
        "package_bytes": sum(p.size_bytes for p in packages),
        "checksums": [p.checksum[:12] for p in packages],
    }
