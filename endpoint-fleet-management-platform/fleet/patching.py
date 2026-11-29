"""OS update and patch compliance.

Each platform has a target (minimum) OS version. A device is compliant
when its installed version is at or above the target; otherwise it is
overdue, with a severity based on how far behind it is. Version
comparison is numeric per dotted segment, so 14.2 beats 14.10's trap
(14.2 < 14.10 is handled by segment-wise comparison, not string sort).
"""


def parse_version(version):
    parts = []
    for segment in str(version).split("."):
        digits = "".join(ch for ch in segment if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def version_at_least(installed, target):
    a = parse_version(installed)
    b = parse_version(target)
    length = max(len(a), len(b))
    a += (0,) * (length - len(a))
    b += (0,) * (length - len(b))
    return a >= b


class PatchPolicy:
    """Target OS version per platform."""

    def __init__(self, targets):
        self.targets = dict(targets)

    def target_for(self, platform):
        return self.targets.get(platform)

    def is_compliant(self, device):
        target = self.target_for(device.platform)
        if target is None:
            return None  # no policy for this platform
        return version_at_least(device.os_version, target)


class PatchTracker:
    """Per-device patch state and fleet-wide overdue list."""

    def __init__(self, policy):
        self.policy = policy
        self._versions = {}  # serial -> installed OS version

    def report_version(self, serial, os_version):
        self._versions[serial] = os_version

    def overdue_devices(self, devices):
        """Enrolled devices below their platform target, worst first."""
        overdue = []
        for device in devices:
            if device.state != "enrolled":
                continue
            version = self._versions.get(device.serial, device.os_version)
            target = self.policy.target_for(device.platform)
            if target is None:
                continue
            if not version_at_least(version, target):
                behind = self._segments_behind(version, target)
                overdue.append((device, version, target, behind))
        overdue.sort(key=lambda row: -row[3])
        return overdue

    @staticmethod
    def _segments_behind(installed, target):
        a = parse_version(installed)
        b = parse_version(target)
        return sum(max(0, t - i) for i, t in zip(a, b))

    def compliance_rate(self, devices):
        enrolled = [d for d in devices if d.state == "enrolled"]
        if not enrolled:
            return 1.0
        ok = sum(1 for d in enrolled if self.policy.is_compliant(d) is not False)
        return ok / len(enrolled)
