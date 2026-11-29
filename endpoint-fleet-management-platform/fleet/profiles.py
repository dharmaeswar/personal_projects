"""Configuration profiles: Wi-Fi, VPN and security controls.

A profile declares settings for one or more platforms. Profiles are
validated on creation (unknown platform or missing required keys are
rejected) and assigned to device groups; a device only receives the
profiles that target its platform.
"""

from dataclasses import dataclass, field

PROFILE_KINDS = ("wifi", "vpn", "security", "restrictions")

# Settings every profile of a kind must declare.
REQUIRED_SETTINGS = {
    "wifi": ("ssid", "security_type"),
    "vpn": ("server", "protocol"),
    "security": ("disk_encryption", "firewall"),
    "restrictions": ("allow_usb_storage",),
}


@dataclass
class ConfigProfile:
    name: str
    kind: str
    platforms: list
    settings: dict
    version: int = 1

    def __post_init__(self):
        if self.kind not in PROFILE_KINDS:
            raise ValueError(f"unknown profile kind: {self.kind!r}")
        for platform in self.platforms:
            if platform not in ("macOS", "Windows", "Linux", "Android", "iOS", "iPadOS"):
                raise ValueError(f"unsupported platform: {platform!r}")
        missing = [k for k in REQUIRED_SETTINGS[self.kind] if k not in self.settings]
        if missing:
            raise ValueError(f"profile {self.name!r} missing settings: {missing}")

    def applies_to(self, platform):
        return platform in self.platforms


class ProfileStore:
    """Profiles plus group assignments."""

    def __init__(self):
        self._profiles = {}
        self._assignments = {}  # group name -> set of profile names

    def add(self, profile):
        if profile.name in self._profiles:
            return False
        self._profiles[profile.name] = profile
        return True

    def get(self, name):
        return self._profiles.get(name)

    def assign(self, group, profile_name):
        if profile_name not in self._profiles:
            return False
        self._assignments.setdefault(group, set()).add(profile_name)
        return True

    def profiles_for_device(self, device):
        """Profiles assigned to the device's groups, filtered to its platform."""
        names = set()
        for group in device.tags:
            names |= self._assignments.get(group, set())
        return [
            self._profiles[n]
            for n in sorted(names)
            if self._profiles[n].applies_to(device.platform)
        ]

    def count(self):
        return len(self._profiles)
