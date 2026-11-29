import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fleet import (  # noqa: E402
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
from fleet.patching import parse_version, version_at_least  # noqa: E402


def make_device(serial="MBP-001", platform="macOS", version="15.2", org="internal", tags=None):
    return Device(serial, platform, version, org, tags=tags or [])


# --- devices ---

def test_enroll_sets_state_and_rejects_duplicates():
    registry = DeviceRegistry()
    assert registry.enroll(make_device()) is True
    assert registry.enroll(make_device()) is False
    assert registry.get("MBP-001").state == "enrolled"


def test_unsupported_platform_rejected():
    with pytest.raises(ValueError):
        Device("X-1", "ChromeOS", "1.0", "internal")


def test_unenroll_and_retire():
    registry = DeviceRegistry()
    registry.enroll(make_device())
    assert registry.unenroll("MBP-001") is True
    assert registry.unenroll("MBP-001") is False  # already unenrolled
    assert registry.retire("MBP-001") is True
    assert registry.get("MBP-001").state == "retired"


def test_partner_scoping_hides_other_orgs_devices():
    registry = DeviceRegistry()
    registry.enroll(make_device("A-1", "Android", "15.0", "partner-acme", ["partner"]))
    registry.enroll(make_device("B-1", "Android", "15.0", "partner-beta", ["partner"]))
    registry.enroll(make_device("I-1", "macOS", "15.2", "internal"))
    seen = [d.serial for d in registry.devices_for_org("partner-acme")]
    assert seen == ["A-1"]


def test_count_by_platform():
    registry = DeviceRegistry()
    for serial, platform in [("M-1", "macOS"), ("M-2", "macOS"), ("W-1", "Windows")]:
        registry.enroll(make_device(serial, platform, "15.2" if platform == "macOS" else "11.24"))
    counts = registry.count_by_platform()
    assert counts["macOS"] == 2 and counts["Windows"] == 1 and counts["Linux"] == 0


# --- profiles ---

def test_profile_requires_its_settings():
    with pytest.raises(ValueError):
        ConfigProfile("bad-wifi", "wifi", ["macOS"], {"ssid": "CorpNet"})
    profile = ConfigProfile("wifi", "wifi", ["macOS"], {"ssid": "CorpNet", "security_type": "WPA3"})
    assert profile.applies_to("macOS") and not profile.applies_to("Windows")


def test_profiles_for_device_filters_by_platform_and_group():
    store = ProfileStore()
    store.add(ConfigProfile("wifi", "wifi", ["macOS", "Windows"],
                            {"ssid": "CorpNet", "security_type": "WPA3"}))
    store.add(ConfigProfile("mac-only", "security", ["macOS"],
                            {"disk_encryption": True, "firewall": True}))
    store.add(ConfigProfile("win-only", "security", ["Windows"],
                            {"disk_encryption": True, "firewall": True}))
    store.assign("eng", "wifi")
    store.assign("eng", "mac-only")
    store.assign("eng", "win-only")
    mac = make_device(tags=["eng"])
    assert [p.name for p in store.profiles_for_device(mac)] == ["mac-only", "wifi"]
    assert store.assign("eng", "no-such-profile") is False


# --- apps ---

def test_canary_is_first_slice_of_targets():
    deploy = AppDeployment("agent", "1.0", ["macOS", "Windows"], canary_percent=25)
    devices = [make_device(f"M-{i}", "macOS") for i in range(4)]
    devices.append(make_device("L-1", "Linux"))
    assert [d.serial for d in deploy.canary_devices(devices)] == ["M-0"]
    assert len(deploy.target_devices(devices)) == 4


def test_failed_install_retries_then_exhausts():
    deploy = AppDeployment("agent", "1.0", ["macOS"])
    deploy.mark("M-1", "failed")
    deploy.mark("M-1", "failed")
    deploy.mark("M-1", "failed")
    assert deploy.retry("M-1") is False  # 3 retries used up
    assert deploy.summary()["exhausted_retries"] == 1
    assert deploy.retry("M-2") is False  # never failed


def test_retry_resets_failed_to_pending():
    deploy = AppDeployment("agent", "1.0", ["macOS"])
    deploy.mark("M-1", "failed")
    assert deploy.retry("M-1") is True
    assert deploy.states["M-1"] == "pending"


# --- patching ---

def test_version_comparison_is_numeric_not_lexical():
    assert parse_version("14.10") > parse_version("14.2")
    assert version_at_least("14.10", "14.2") is True
    assert version_at_least("15.2", "15.0") is True
    assert version_at_least("14.6", "15.0") is False
    assert version_at_least("11.24", "11.23") is True


def test_overdue_devices_lists_only_enrolled_below_target():
    policy = PatchPolicy({"macOS": "15.0", "Windows": "11.23"})
    tracker = PatchTracker(policy)
    registry = DeviceRegistry()
    registry.enroll(make_device("M-1", "macOS", "15.2"))
    registry.enroll(make_device("M-2", "macOS", "14.6"))
    registry.enroll(make_device("W-1", "Windows", "11.24"))
    registry.enroll(make_device("W-2", "Windows", "10.22"))
    retired = make_device("M-3", "macOS", "13.0")
    registry.enroll(retired)
    registry.retire("M-3")
    overdue = tracker.overdue_devices(registry.all_devices())
    assert [d.serial for d, _, _, _ in overdue] == ["W-2", "M-2"]  # worst-first by segments behind
    assert tracker.compliance_rate(registry.all_devices()) == pytest.approx(0.5)


def test_policy_without_target_returns_none():
    policy = PatchPolicy({"macOS": "15.0"})
    assert policy.is_compliant(make_device("W-1", "Windows", "11.24")) is None


# --- certs ---

def test_cert_issue_blocks_duplicate_live_cert():
    store = CertStore()
    cert = Certificate("M-1", "wifi", 0, 365, "fp-1")
    assert store.issue(cert) is True
    assert store.issue(Certificate("M-1", "wifi", 10, 400, "fp-2")) is False


def test_cert_renewal_and_expiry_window():
    store = CertStore()
    store.issue(Certificate("M-1", "wifi", 0, 30, "fp-1"))
    store.issue(Certificate("M-2", "wifi", 0, 200, "fp-2"))
    assert store.get("M-1", "wifi").days_left(25) == 5
    assert [c.serial for c in store.expiring_within(25, 30)] == ["M-1"]
    assert store.renew("M-1", "wifi", 25, 390, "fp-3") is True
    assert store.get("M-1", "wifi").days_left(25) == 365
    assert store.renew("M-9", "wifi", 25, 390, "fp-9") is False


def test_expired_cert_detected():
    store = CertStore()
    store.issue(Certificate("M-1", "vpn", 0, 10, "fp-1"))
    assert [c.serial for c in store.expired(11)] == ["M-1"]


def test_cert_requires_valid_dates():
    with pytest.raises(ValueError):
        Certificate("M-1", "wifi", 10, 10, "fp-1")


# --- compliance ---

def test_compliance_report_names_each_failure():
    policy = PatchPolicy({"macOS": "15.0"})
    certs = CertStore()
    certs.issue(Certificate("M-1", "wifi", 0, 365, "fp-1"))
    certs.issue(Certificate("M-1", "vpn", 0, 365, "fp-2"))
    certs.issue(Certificate("M-2", "wifi", 0, 365, "fp-3"))
    certs.issue(Certificate("M-2", "vpn", 0, 5, "fp-4"))  # expired at day 10
    checker = ComplianceChecker(policy, certs)
    registry = DeviceRegistry()
    registry.enroll(make_device("M-1", "macOS", "15.2"))
    registry.enroll(make_device("M-2", "macOS", "14.6"))
    report = checker.fleet_report(
        registry.all_devices(), 10,
        {"M-1": {"disk_encryption": True, "firewall": True},
         "M-2": {"disk_encryption": False, "firewall": True}},
    )
    assert report["total_enrolled"] == 2
    assert report["compliant"] == 1
    assert report["compliance_rate"] == pytest.approx(0.5)
    failures = report["failures"]["M-2"]
    assert "disk encryption off" in failures
    assert "OS 14.6 below target 15.0" in failures
    assert "vpn certificate expired" in failures
