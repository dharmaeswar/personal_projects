"""Demo: enroll a synthetic 12-device fleet, push profiles and an app,
check patch compliance and certificates, and print a fleet report.

Run: python3 run_fleet_demo.py
Writes: fleet_demo_report.json
"""

import json
import os

from fleet import (
    AppDeployment,
    CertStore,
    Certificate,
    ComplianceChecker,
    ConfigProfile,
    Device,
    DeviceRegistry,
    PatchPolicy,
    PatchTracker,
    ProfileStore,
)

TODAY = 100  # synthetic "day number" for cert expiry math


def build_fleet():
    registry = DeviceRegistry()
    devices = [
        Device("MBP-001", "macOS", "15.2", "internal", tags=["eng", "sf"]),
        Device("MBP-002", "macOS", "14.6", "internal", tags=["eng", "sf"]),
        Device("WIN-101", "Windows", "11.24", "internal", tags=["ops", "sf"]),
        Device("WIN-102", "Windows", "10.22", "internal", tags=["ops", "sf"]),
        Device("LIN-201", "Linux", "24.04", "internal", tags=["eng", "remote"]),
        Device("LIN-202", "Linux", "22.04", "internal", tags=["eng", "remote"]),
        Device("AND-301", "Android", "15.0", "partner-acme", tags=["partner"]),
        Device("AND-302", "Android", "13.0", "partner-acme", tags=["partner"]),
        Device("IOS-401", "iOS", "18.2", "partner-acme", tags=["partner"]),
        Device("IPD-501", "iPadOS", "18.1", "internal", tags=["field"]),
        Device("MBP-003", "macOS", "15.1", "partner-beta", tags=["partner"]),
        Device("WIN-103", "Windows", "11.23", "partner-beta", tags=["partner"]),
    ]
    for device in devices:
        registry.enroll(device)
    return registry


def main():
    registry = build_fleet()
    enrolled = registry.enrolled_devices()

    profiles = ProfileStore()
    profiles.add(ConfigProfile("corp-wifi", "wifi", ["macOS", "Windows", "Linux", "Android", "iOS", "iPadOS"],
                               {"ssid": "CorpNet", "security_type": "WPA3-Enterprise"}))
    profiles.add(ConfigProfile("corp-vpn", "vpn", ["macOS", "Windows", "Linux", "Android", "iOS", "iPadOS"],
                               {"server": "vpn.example.invalid", "protocol": "WireGuard"}))
    profiles.add(ConfigProfile("baseline-security", "security",
                               ["macOS", "Windows", "Linux"],
                               {"disk_encryption": True, "firewall": True}))
    for group in ("eng", "ops", "field", "partner"):
        profiles.assign(group, "corp-wifi")
        profiles.assign(group, "corp-vpn")
    profiles.assign("eng", "baseline-security")
    profiles.assign("ops", "baseline-security")

    deploy = AppDeployment("endpoint-agent", "2.4.0",
                           ["macOS", "Windows", "Linux"], canary_percent=25)
    canary = deploy.canary_devices(enrolled)
    for device in canary:
        deploy.mark(device.serial, "installed")
    for device in deploy.target_devices(enrolled):
        if device.serial not in deploy.states:
            deploy.mark(device.serial, "pending")

    policy = PatchPolicy({"macOS": "15.0", "Windows": "11.23", "Linux": "24.04",
                          "Android": "14.0", "iOS": "18.0", "iPadOS": "18.0"})
    tracker = PatchTracker(policy)
    for device in enrolled:
        tracker.report_version(device.serial, device.os_version)
    overdue = tracker.overdue_devices(enrolled)

    certs = CertStore()
    for i, device in enumerate(enrolled):
        for kind in ("wifi", "vpn"):
            # Two devices get certs that expire soon; one is already expired.
            expires = TODAY + 5 if device.serial in ("MBP-002", "AND-302") else TODAY + 180
            if device.serial == "WIN-102" and kind == "vpn":
                expires = TODAY - 2
            certs.issue(Certificate(device.serial, kind, TODAY - 100, expires,
                                    f"fp-{device.serial}-{kind}"))

    controls = {
        "MBP-001": {"disk_encryption": True, "firewall": True},
        "MBP-002": {"disk_encryption": True, "firewall": True},
        "WIN-101": {"disk_encryption": True, "firewall": True},
        "WIN-102": {"disk_encryption": False, "firewall": True},
        "LIN-201": {"disk_encryption": True, "firewall": True},
        "LIN-202": {"disk_encryption": True, "firewall": False},
        "AND-301": {"disk_encryption": True, "firewall": True},
        "AND-302": {"disk_encryption": True, "firewall": True},
        "IOS-401": {"disk_encryption": True, "firewall": True},
        "IPD-501": {"disk_encryption": True, "firewall": True},
        "MBP-003": {"disk_encryption": True, "firewall": True},
        "WIN-103": {"disk_encryption": True, "firewall": True},
    }
    checker = ComplianceChecker(policy, certs, profiles)
    report = checker.fleet_report(enrolled, TODAY, controls)

    demo = {
        "total_enrolled": len(enrolled),
        "count_by_platform": registry.count_by_platform(),
        "partner_acme_devices": [d.serial for d in registry.devices_for_org("partner-acme")],
        "profiles_for_mbp001": [p.name for p in profiles.profiles_for_device(registry.get("MBP-001"))],
        "canary_devices": [d.serial for d in canary],
        "app_summary": deploy.summary(),
        "overdue_patch_devices": [
            {"serial": d.serial, "installed": v, "target": t} for d, v, t, _ in overdue
        ],
        "patch_compliance_rate": round(tracker.compliance_rate(enrolled), 3),
        "certs_expiring_within_30_days": [
            {"serial": c.serial, "kind": c.kind, "days_left": c.days_left(TODAY)}
            for c in certs.expiring_within(TODAY, 30)
        ],
        "fleet_compliance": report,
    }
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fleet_demo_report.json")
    with open(out, "w") as fh:
        json.dump(demo, fh, indent=2)
    print(f"enrolled: {len(enrolled)} devices")
    print(f"by platform: {registry.count_by_platform()}")
    print(f"partner-acme sees: {demo['partner_acme_devices']}")
    print(f"canary (25%): {demo['canary_devices']}")
    print(f"overdue patches: {[o['serial'] for o in demo['overdue_patch_devices']]}")
    print(f"patch compliance rate: {demo['patch_compliance_rate']}")
    print(f"certs expiring within 30 days: {len(demo['certs_expiring_within_30_days'])}")
    print(f"fleet compliance: {report['compliant']}/{report['total_enrolled']} "
          f"({report['compliance_rate']:.0%})")
    print(f"report written to {out}")


if __name__ == "__main__":
    main()
