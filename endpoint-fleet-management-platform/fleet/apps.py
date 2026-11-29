"""Staged app deployment.

An app rolls out to a fleet in stages: a canary percentage first, then
the rest. Each device reports an install state; failed installs are
retried up to a limit and then marked failed so they surface in the
compliance report instead of being retried forever.
"""

from dataclasses import dataclass, field

INSTALL_STATES = ("pending", "installing", "installed", "failed")
MAX_RETRIES = 3


@dataclass
class AppDeployment:
    app_name: str
    version: str
    platforms: list
    canary_percent: int = 10
    states: dict = field(default_factory=dict)  # serial -> state
    retries: dict = field(default_factory=dict)  # serial -> retry count

    def __post_init__(self):
        if not 0 < self.canary_percent <= 100:
            raise ValueError("canary_percent must be between 1 and 100")

    def target_devices(self, devices):
        """Devices on a supported platform, in serial order (deterministic)."""
        targets = [d for d in devices if d.platform in self.platforms]
        return sorted(targets, key=lambda d: d.serial)

    def canary_devices(self, devices):
        targets = self.target_devices(devices)
        count = max(1, len(targets) * self.canary_percent // 100)
        return targets[:count]

    def mark(self, serial, state):
        if state not in INSTALL_STATES:
            raise ValueError(f"unknown install state: {state!r}")
        self.states[serial] = state
        if state == "failed":
            self.retries[serial] = self.retries.get(serial, 0) + 1
        return True

    def retry(self, serial):
        """Retry a failed install; False when the retry limit is reached."""
        if self.states.get(serial) != "failed":
            return False
        if self.retries.get(serial, 0) >= MAX_RETRIES:
            return False
        self.states[serial] = "pending"
        return True

    def summary(self):
        counts = {s: 0 for s in INSTALL_STATES}
        for state in self.states.values():
            counts[state] += 1
        counts["exhausted_retries"] = sum(
            1 for s, n in self.retries.items()
            if n >= MAX_RETRIES and self.states.get(s) == "failed"
        )
        return counts


class AppStore:
    """Deployments keyed by app name."""

    def __init__(self):
        self._apps = {}

    def add(self, deployment):
        if deployment.app_name in self._apps:
            return False
        self._apps[deployment.app_name] = deployment
        return True

    def get(self, app_name):
        return self._apps.get(app_name)
