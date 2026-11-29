"""Fleet compliance report.

One check per security control per enrolled device: disk encryption on,
firewall on, OS version at target, and a live Wi-Fi/VPN certificate
where one is required. The report names every failing device and the
exact control that failed, so the fleet team can fix the device instead
of re-checking the whole fleet.
"""

from .patching import version_at_least


class ComplianceChecker:
    def __init__(self, patch_policy, cert_store, profile_store=None):
        self.patch_policy = patch_policy
        self.cert_store = cert_store
        self.profile_store = profile_store

    def check_device(self, device, today, controls):
        """controls: dict with keys disk_encryption, firewall (bools).

        Returns a list of failure strings; empty means compliant.
        """
        failures = []
        if not controls.get("disk_encryption", False):
            failures.append("disk encryption off")
        if not controls.get("firewall", False):
            failures.append("firewall off")
        target = self.patch_policy.target_for(device.platform)
        if target is not None and not version_at_least(device.os_version, target):
            failures.append(f"OS {device.os_version} below target {target}")
        for kind in ("wifi", "vpn"):
            cert = self.cert_store.get(device.serial, kind)
            if cert is None:
                failures.append(f"missing {kind} certificate")
            elif cert.is_expired(today):
                failures.append(f"{kind} certificate expired")
        return failures

    def fleet_report(self, devices, today, controls_by_serial):
        """controls_by_serial: serial -> controls dict (see check_device)."""
        enrolled = [d for d in devices if d.state == "enrolled"]
        failures = {}
        for device in enrolled:
            found = self.check_device(device, today, controls_by_serial.get(device.serial, {}))
            if found:
                failures[device.serial] = found
        compliant = len(enrolled) - len(failures)
        return {
            "total_enrolled": len(enrolled),
            "compliant": compliant,
            "non_compliant": len(failures),
            "compliance_rate": (compliant / len(enrolled)) if enrolled else 1.0,
            "failures": failures,
        }
