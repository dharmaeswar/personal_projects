"""Device enrollment and registry.

Devices enroll on one of the five supported platforms. A device belongs
to exactly one owner organisation (internal or a partner). Partner
scoping is enforced at read time: a partner query only returns devices
owned by that partner.
"""

from dataclasses import dataclass, field

SUPPORTED_PLATFORMS = ("macOS", "Windows", "Linux", "Android", "iOS", "iPadOS")

ENROLLMENT_STATES = ("pending", "enrolled", "unenrolled", "retired")


@dataclass
class Device:
    """One managed endpoint."""

    serial: str
    platform: str
    os_version: str
    owner_org: str
    state: str = "pending"
    enrolled_by: str = ""
    tags: list = field(default_factory=list)

    def __post_init__(self):
        if self.platform not in SUPPORTED_PLATFORMS:
            raise ValueError(f"unsupported platform: {self.platform!r}")
        if self.state not in ENROLLMENT_STATES:
            raise ValueError(f"unknown enrollment state: {self.state!r}")
        if not self.serial:
            raise ValueError("serial must not be empty")


class DeviceRegistry:
    """In-memory registry of enrolled devices."""

    def __init__(self):
        self._devices = {}

    def enroll(self, device):
        """Enroll a device; returns False if the serial is already enrolled."""
        if device.serial in self._devices:
            return False
        device.state = "enrolled"
        self._devices[device.serial] = device
        return True

    def unenroll(self, serial):
        device = self._devices.get(serial)
        if device is None or device.state != "enrolled":
            return False
        device.state = "unenrolled"
        return True

    def retire(self, serial):
        device = self._devices.get(serial)
        if device is None:
            return False
        device.state = "retired"
        return True

    def get(self, serial):
        return self._devices.get(serial)

    def all_devices(self):
        return list(self._devices.values())

    def enrolled_devices(self):
        return [d for d in self._devices.values() if d.state == "enrolled"]

    def devices_for_org(self, org):
        """Partner scoping: only devices owned by this organisation."""
        return [d for d in self.enrolled_devices() if d.owner_org == org]

    def by_platform(self, platform):
        if platform not in SUPPORTED_PLATFORMS:
            raise ValueError(f"unsupported platform: {platform!r}")
        return [d for d in self.enrolled_devices() if d.platform == platform]

    def count_by_platform(self):
        counts = {p: 0 for p in SUPPORTED_PLATFORMS}
        for device in self.enrolled_devices():
            counts[device.platform] += 1
        return counts
