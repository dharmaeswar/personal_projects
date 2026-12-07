"""Edge compute provisioning for a managed device fleet.

Models the provisioning side of an edge fleet: an OS image is built for
one hardware platform (x86, ARM, NVIDIA GPU, embedded), assigned to a
device at a site, then the device moves through provisioning stages —
imaging, certificate issuance, configuration, health check — until it is
ready. Provisioning runs in staged waves (a canary slice first, then the
rest), tracks how long each device took, and surfaces devices that failed
a stage or report degraded disk I/O so they can be fixed before they
serve traffic.
"""

from dataclasses import dataclass, field

HARDWARE_PLATFORMS = ("x86", "ARM", "NVIDIA-GPU", "embedded")
IMAGE_BUILD_TOOLS = ("yocto", "mkosi")
PROVISION_STAGES = (
    "queued",
    "imaging",
    "certifying",
    "configuring",
    "health-check",
    "ready",
    "failed",
)
STAGE_ORDER = {stage: i for i, stage in enumerate(PROVISION_STAGES)}


@dataclass
class OSImage:
    """One bootable OS image for a hardware platform."""

    name: str
    version: str
    hardware: str
    build_tool: str
    size_mb: int

    def __post_init__(self):
        if self.hardware not in HARDWARE_PLATFORMS:
            raise ValueError(f"unsupported hardware platform: {self.hardware!r}")
        if self.build_tool not in IMAGE_BUILD_TOOLS:
            raise ValueError(f"unsupported image build tool: {self.build_tool!r}")
        if self.size_mb <= 0:
            raise ValueError("image size must be positive")


@dataclass
class EdgeDevice:
    """One edge compute device waiting to be provisioned."""

    serial: str
    hardware: str
    site: str
    image: OSImage = None
    stage: str = "queued"
    provision_minutes: int = 0
    disk_io_degraded: bool = False
    kernel_ok: bool = True
    cert_ok: bool = False
    fail_reason: str = ""

    def __post_init__(self):
        if self.hardware not in HARDWARE_PLATFORMS:
            raise ValueError(f"unsupported hardware platform: {self.hardware!r}")
        if self.stage not in PROVISION_STAGES:
            raise ValueError(f"unknown provision stage: {self.stage!r}")
        if self.image is not None and self.image.hardware != self.hardware:
            raise ValueError("image hardware does not match device hardware")

    def assign_image(self, image):
        """Assign an OS image; False when the image is for other hardware."""
        if image.hardware != self.hardware:
            return False
        self.image = image
        return True


class EdgeProvisioner:
    """Runs provisioning waves across sites for a fleet of edge devices."""

    def __init__(self, canary_percent=25):
        if not 0 < canary_percent <= 100:
            raise ValueError("canary_percent must be between 1 and 100")
        self.canary_percent = canary_percent
        self._devices = {}

    def add(self, device):
        """Add a device to the fleet; False if the serial is already known."""
        if device.serial in self._devices:
            return False
        self._devices[device.serial] = device
        return True

    def get(self, serial):
        return self._devices.get(serial)

    def wave_devices(self, site=None):
        """Devices for one wave, in serial order; canary slice first."""
        devices = [d for d in self._devices.values() if site is None or d.site == site]
        devices = sorted(devices, key=lambda d: d.serial)
        count = max(1, len(devices) * self.canary_percent // 100)
        return devices[:count], devices[count:]

    def advance(self, serial, minutes):
        """Move a device one stage forward; False when it cannot advance."""
        device = self._devices.get(serial)
        if device is None or device.stage in ("ready", "failed"):
            return False
        if device.stage == "queued" and device.image is None:
            return False
        if device.stage == "certifying":
            device.cert_ok = True
        if device.stage == "health-check":
            if device.disk_io_degraded or not device.kernel_ok:
                device.stage = "failed"
                device.provision_minutes += minutes
                return True
        device.stage = PROVISION_STAGES[STAGE_ORDER[device.stage] + 1]
        device.provision_minutes += minutes
        return True

    def fail(self, serial, reason=""):
        """Mark a device failed; the reason is kept on the record."""
        device = self._devices.get(serial)
        if device is None or device.stage in ("ready", "failed"):
            return False
        device.stage = "failed"
        device.fail_reason = reason
        return True

    def needs_attention(self):
        """Devices failed at any stage or reporting degraded disk I/O."""
        return sorted(
            (d for d in self._devices.values()
             if d.stage == "failed" or d.disk_io_degraded),
            key=lambda d: d.serial,
        )

    def summary(self):
        """Stage counts plus average provisioning time for ready devices."""
        counts = {s: 0 for s in PROVISION_STAGES}
        ready_times = []
        for device in self._devices.values():
            counts[device.stage] += 1
            if device.stage == "ready":
                ready_times.append(device.provision_minutes)
        counts["devices"] = len(self._devices)
        counts["avg_provision_minutes"] = (
            round(sum(ready_times) / len(ready_times), 1) if ready_times else 0
        )
        return counts
