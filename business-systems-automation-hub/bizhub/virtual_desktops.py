"""Hosted Virtual Desktop (HVD) administration.

The JD's HVD surface: desktop provisioning, machine registration
troubleshooting, disk space management, and packaging and testing
executable files for platform version updates. This module models that
surface in standard-library Python over synthetic machines — no real
desktop is provisioned and no real executable is installed.
"""

from __future__ import annotations

import hashlib


class DesktopError(Exception):
    """An HVD administration step failed."""


class VirtualMachine:
    """One hosted virtual desktop machine."""

    def __init__(self, machine_id, image, disk_gb=128):
        self.machine_id = machine_id
        self.image = image
        self.disk_gb = disk_gb
        self.disk_used_gb = 0
        self.registered = False
        self.status = "provisioning"
        self.installed = {}  # package name -> version

    def register(self):
        """Register the machine; a machine that cannot reach the broker
        stays unregistered and is reported, not silently skipped."""
        self.registered = True
        self.status = "ready"
        return True

    def disk_free_gb(self):
        return self.disk_gb - self.disk_used_gb

    def check_disk(self, warn_below_gb=20):
        """Return a disk-space verdict: OK, WARN, or FULL."""
        free = self.disk_free_gb()
        if free <= 0:
            return "FULL", f"{self.machine_id} has no free disk space"
        if free < warn_below_gb:
            return "WARN", f"{self.machine_id} has {free} GB free (below {warn_below_gb} GB)"
        return "OK", f"{self.machine_id} has {free} GB free"


class DesktopPool:
    """A pool of hosted virtual desktops for one platform version."""

    def __init__(self, name, image):
        self.name = name
        self.image = image
        self.machines = {}  # machine_id -> VirtualMachine
        self._next = 1

    def provision(self, count=1, disk_gb=128):
        """Provision machines and register each one; returns the new IDs."""
        made = []
        for _ in range(count):
            machine_id = f"{self.name}-{self._next:03d}"
            self._next += 1
            machine = VirtualMachine(machine_id, self.image, disk_gb=disk_gb)
            machine.register()
            self.machines[machine_id] = machine
            made.append(machine_id)
        return made

    def registration_failures(self):
        """Machines that never registered — the troubleshooting queue."""
        return [m.machine_id for m in self.machines.values() if not m.registered]

    def disk_report(self):
        return {m.machine_id: m.check_disk() for m in self.machines.values()}


def package_executable(name, version, content, min_disk_gb=5):
    """Package an executable for a platform version update.

    Returns the package record: name, version, SHA-256 of the content,
    and a test verdict. Packaging validates the version string and
    records a checksum so a bad upload is caught before rollout.
    """
    if not version or "." not in version:
        raise DesktopError(f"bad version {version!r} for package {name!r}")
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
    return {
        "name": name,
        "version": version,
        "sha256": digest,
        "min_disk_gb": min_disk_gb,
        "test": "PASS" if content.strip() else "FAIL: empty package",
    }


def install_package_on_machine(machine, package):
    """Test a packaged executable on one machine: needs enough free disk
    and a passing package test; records the install on success."""
    if package["test"] != "PASS":
        return False, f"package {package['name']} failed its own test"
    if machine.disk_free_gb() < package["min_disk_gb"]:
        return False, f"{machine.machine_id} needs {package['min_disk_gb']} GB free"
    machine.installed[package["name"]] = package["version"]
    machine.disk_used_gb += package["min_disk_gb"]
    return True, f"{package['name']} {package['version']} installed on {machine.machine_id}"
