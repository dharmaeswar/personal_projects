import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fleet.edge_provisioning import (  # noqa: E402
    HARDWARE_PLATFORMS,
    EdgeDevice,
    EdgeProvisioner,
    OSImage,
)


def make_image(hardware="ARM", version="1.4.0", tool="yocto"):
    return OSImage("uwc-edge", version, hardware, tool, 512)


def make_device(serial="EDGE-001", hardware="ARM", site="AUS-1"):
    return EdgeDevice(serial, hardware, site)


def provision_to_ready(provisioner, serial, minutes=2):
    """Advance a device through every stage until it is ready."""
    while True:
        device = provisioner.get(serial)
        if device.stage in ("ready", "failed"):
            return device.stage
        assert provisioner.advance(serial, minutes) is True


# --- images ---

def test_image_rejects_unknown_hardware():
    with pytest.raises(ValueError):
        OSImage("img", "1.0", "RISC-V", "yocto", 100)


def test_image_rejects_unknown_build_tool():
    with pytest.raises(ValueError):
        OSImage("img", "1.0", "x86", "buildroot", 100)


def test_image_rejects_non_positive_size():
    with pytest.raises(ValueError):
        OSImage("img", "1.0", "x86", "mkosi", 0)


# --- device / image assignment ---

def test_assign_image_rejects_wrong_hardware():
    device = make_device(hardware="ARM")
    assert device.assign_image(make_image(hardware="x86")) is False
    assert device.image is None


def test_assign_image_accepts_matching_hardware():
    device = make_device(hardware="NVIDIA-GPU")
    assert device.assign_image(make_image(hardware="NVIDIA-GPU")) is True
    assert device.image.version == "1.4.0"


def test_device_rejects_image_for_other_hardware():
    with pytest.raises(ValueError):
        EdgeDevice("E-1", "ARM", "AUS-1", image=make_image(hardware="x86"))


# --- provisioning flow ---

def test_advance_requires_image_from_queued():
    provisioner = EdgeProvisioner()
    provisioner.add(make_device())
    assert provisioner.advance("EDGE-001", 2) is False
    assert provisioner.get("EDGE-001").stage == "queued"


def test_full_provisioning_run_reaches_ready():
    provisioner = EdgeProvisioner()
    device = make_device()
    device.assign_image(make_image())
    provisioner.add(device)
    assert provision_to_ready(provisioner, "EDGE-001") == "ready"
    assert provisioner.get("EDGE-001").cert_ok is True
    assert provisioner.get("EDGE-001").provision_minutes == 10


def test_degraded_disk_io_fails_at_health_check():
    provisioner = EdgeProvisioner()
    device = make_device()
    device.assign_image(make_image())
    device.disk_io_degraded = True
    provisioner.add(device)
    assert provision_to_ready(provisioner, "EDGE-001") == "failed"
    assert provisioner.get("EDGE-001").stage == "failed"


def test_bad_kernel_fails_at_health_check():
    provisioner = EdgeProvisioner()
    device = make_device()
    device.assign_image(make_image())
    device.kernel_ok = False
    provisioner.add(device)
    assert provision_to_ready(provisioner, "EDGE-001") == "failed"


def test_advance_on_ready_or_failed_returns_false():
    provisioner = EdgeProvisioner()
    device = make_device()
    device.assign_image(make_image())
    provisioner.add(device)
    provision_to_ready(provisioner, "EDGE-001")
    assert provisioner.advance("EDGE-001", 1) is False


def test_fail_records_reason_and_blocks_further_advance():
    provisioner = EdgeProvisioner()
    provisioner.add(make_device())
    assert provisioner.fail("EDGE-001", "image download timed out") is True
    device = provisioner.get("EDGE-001")
    assert device.stage == "failed"
    assert device.fail_reason == "image download timed out"
    assert provisioner.advance("EDGE-001", 1) is False


# --- waves and reporting ---

def test_wave_splits_canary_first():
    provisioner = EdgeProvisioner(canary_percent=25)
    for i in range(8):
        provisioner.add(make_device(serial=f"EDGE-{i:03d}"))
    canary, rest = provisioner.wave_devices()
    assert [d.serial for d in canary] == ["EDGE-000", "EDGE-001"]
    assert len(rest) == 6


def test_wave_filters_by_site():
    provisioner = EdgeProvisioner()
    provisioner.add(make_device(serial="EDGE-001", site="AUS-1"))
    provisioner.add(make_device(serial="EDGE-002", site="AUS-2"))
    canary, rest = provisioner.wave_devices(site="AUS-2")
    assert [d.serial for d in canary] == ["EDGE-002"]
    assert rest == []


def test_needs_attention_lists_failed_and_degraded():
    provisioner = EdgeProvisioner()
    good = make_device(serial="EDGE-001")
    good.assign_image(make_image())
    bad = make_device(serial="EDGE-002")
    bad.assign_image(make_image())
    bad.disk_io_degraded = True
    provisioner.add(good)
    provisioner.add(bad)
    provision_to_ready(provisioner, "EDGE-001")
    provision_to_ready(provisioner, "EDGE-002")
    assert [d.serial for d in provisioner.needs_attention()] == ["EDGE-002"]


def test_summary_counts_and_average_time():
    provisioner = EdgeProvisioner()
    ready = make_device(serial="EDGE-001")
    ready.assign_image(make_image())
    queued = make_device(serial="EDGE-002")
    provisioner.add(ready)
    provisioner.add(queued)
    provision_to_ready(provisioner, "EDGE-001", minutes=3)
    summary = provisioner.summary()
    assert summary["ready"] == 1
    assert summary["queued"] == 1
    assert summary["devices"] == 2
    assert summary["avg_provision_minutes"] == 15.0


def test_duplicate_serial_rejected():
    provisioner = EdgeProvisioner()
    assert provisioner.add(make_device()) is True
    assert provisioner.add(make_device()) is False


def test_all_hardware_platforms_accepted():
    for hardware in HARDWARE_PLATFORMS:
        device = EdgeDevice(f"E-{hardware}", hardware, "AUS-1")
        assert device.hardware == hardware
