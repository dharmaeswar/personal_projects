"""Fleet node model: identity, hardware, software versions, lifecycle state."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class LifecycleState(str, Enum):
    UNPROVISIONED = "unprovisioned"
    PROVISIONING = "provisioning"
    ENROLLED = "enrolled"
    IN_SERVICE = "in_service"
    DRAINING = "draining"
    REMEDIATING = "remediating"
    QUARANTINED = "quarantined"
    DECOMMISSIONED = "decommissioned"


@dataclass
class HardwareProfile:
    """Physical facts about a compute node. Values are descriptive only."""

    gpu_count: int = 0
    gpu_model: str = ""
    cpu_count: int = 0
    memory_gb: int = 0
    disk_gb: int = 0
    firmware_version: str = ""
    bmc_version: str = ""


@dataclass
class FleetNode:
    """One GPU/CPU compute node in the fleet."""

    node_id: str
    hostname: str
    site: str  # data-center site, e.g. "us-west-1"
    hardware: HardwareProfile = field(default_factory=HardwareProfile)
    os_version: str = ""
    state: LifecycleState = LifecycleState.UNPROVISIONED
    scheduler_enrolled: bool = False
    # Latest health signals; None means "no signal received".
    gpu_temp_c: float | None = None
    gpu_errors: int = 0
    disk_free_gb: float | None = None
    heartbeat_age_s: int = 0
    services_down: list[str] = field(default_factory=list)
    history: list[str] = field(default_factory=list)

    def record(self, event: str) -> None:
        self.history.append(event)

    @property
    def healthy(self) -> bool:
        """A node is healthy when its signals are all within limits."""
        if self.heartbeat_age_s > 300:
            return False
        if self.gpu_temp_c is not None and self.gpu_temp_c > 85:
            return False
        if self.gpu_errors > 0:
            return False
        if self.disk_free_gb is not None and self.disk_free_gb < 20:
            return False
        return not self.services_down
