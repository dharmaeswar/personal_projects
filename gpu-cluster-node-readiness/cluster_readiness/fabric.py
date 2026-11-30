"""Parallel-filesystem and interconnect health checks (abstracted).

Mirrors the Jump Trading HPC Operations Engineer duties around parallel
filesystems and high-performance interconnects (RDMA fabrics). The checks
work on abstract snapshots — a filesystem has mounts, metadata latency
and throughput; a fabric has links up and an error rate — so the logic
(metadata stalls, a degraded fabric, a mount down) can be tested without
a real Lustre/GPFS install or a real RDMA fabric. No vendor filesystem
or fabric is driven here, and no claim is made about operating one.
"""

from __future__ import annotations

from dataclasses import dataclass

from .checks import FAIL, PASS, WARN, CheckResult

# Demo thresholds, stated so a reviewer can see them. They are not vendor
# guidance and not production tuning values.
MAX_METADATA_LATENCY_MS = 50.0
MIN_THROUGHPUT_GIB_S = 5.0
MAX_CAPACITY_USED_PCT = 90.0
MAX_FABRIC_ERROR_RATE = 0.001
MIN_LINKS_UP_PCT = 95.0


@dataclass
class FilesystemState:
    """One shared filesystem as a synthetic health snapshot."""

    name: str
    kind: str = "parallel"  # parallel | local (only the kind is modeled)
    mounts_ok: bool = True
    metadata_latency_ms: float = 8.0
    throughput_gib_s: float = 20.0
    capacity_used_pct: float = 55.0


@dataclass
class InterconnectState:
    """One high-performance fabric as a synthetic health snapshot."""

    name: str
    kind: str = "rdma"  # rdma | ethernet (only the kind is modeled)
    links_up: int = 32
    links_total: int = 32
    error_rate: float = 0.0  # fraction of packets/frames in error

    @property
    def links_up_pct(self) -> float:
        if self.links_total <= 0:
            return 0.0
        return 100.0 * self.links_up / self.links_total


def check_filesystem(filesystem: FilesystemState) -> CheckResult:
    """Is this shared filesystem healthy enough for running jobs?"""
    problems: list[str] = []
    warnings: list[str] = []
    if not filesystem.mounts_ok:
        problems.append("filesystem mounts are down")
    if filesystem.metadata_latency_ms > MAX_METADATA_LATENCY_MS:
        problems.append(
            "metadata latency high "
            f"({filesystem.metadata_latency_ms:.0f} ms)"
        )
    if filesystem.throughput_gib_s < MIN_THROUGHPUT_GIB_S:
        warnings.append(
            "throughput low "
            f"({filesystem.throughput_gib_s:.1f} GiB/s)"
        )
    if filesystem.capacity_used_pct > MAX_CAPACITY_USED_PCT:
        warnings.append(
            f"capacity nearly full ({filesystem.capacity_used_pct:.0f}% used)"
        )
    if problems:
        return CheckResult(
            f"filesystem:{filesystem.name}", FAIL, "; ".join(problems)
        )
    if warnings:
        return CheckResult(
            f"filesystem:{filesystem.name}", WARN, "; ".join(warnings)
        )
    return CheckResult(
        f"filesystem:{filesystem.name}", PASS,
        f"{filesystem.name} healthy "
        f"({filesystem.metadata_latency_ms:.0f} ms metadata latency, "
        f"{filesystem.throughput_gib_s:.1f} GiB/s)",
    )


def check_interconnect(fabric: InterconnectState) -> CheckResult:
    """Is this fabric healthy enough for running jobs?"""
    problems: list[str] = []
    warnings: list[str] = []
    if fabric.links_up_pct < MIN_LINKS_UP_PCT:
        problems.append(
            "links down "
            f"({fabric.links_up}/{fabric.links_total} up)"
        )
    if fabric.error_rate > MAX_FABRIC_ERROR_RATE:
        problems.append(f"error rate high ({fabric.error_rate:.4f})")
    elif fabric.error_rate > 0:
        warnings.append(f"non-zero error rate ({fabric.error_rate:.4f})")
    if problems:
        return CheckResult(
            f"interconnect:{fabric.name}", FAIL, "; ".join(problems)
        )
    if warnings:
        return CheckResult(
            f"interconnect:{fabric.name}", WARN, "; ".join(warnings)
        )
    return CheckResult(
        f"interconnect:{fabric.name}", PASS,
        f"{fabric.name} healthy "
        f"({fabric.links_up}/{fabric.links_total} links up)",
    )
