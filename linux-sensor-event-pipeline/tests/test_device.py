"""Tests for the simulated embedded device: register map, USB endpoints,
OTA update state machine, watchdog, and the device tick loop.
"""

import zlib

import pytest

from linux_sensor.device import (
    DeviceEvent,
    EmbeddedDevice,
    OtaState,
    OtaUpdate,
    RegisterError,
    RegisterMap,
    TransferType,
    Direction,
    UsbDevice,
    UsbEndpoint,
    UsbError,
    Watchdog,
)


# --- Register map ----------------------------------------------------------

def test_register_read_write_roundtrip():
    regs = RegisterMap({0x10: 0x00})
    regs.write(0x10, 0xAB)
    assert regs.read(0x10) == 0xAB


def test_register_unknown_address_reads_zero():
    assert RegisterMap().read(0x42) == 0x00


def test_register_write_to_readonly_raises():
    regs = RegisterMap({0x00: 0x5A})
    with pytest.raises(RegisterError):
        regs.write(0x00, 0x01)
    assert regs.read(0x00) == 0x5A  # value unchanged


def test_register_value_out_of_range_raises():
    regs = RegisterMap()
    with pytest.raises(RegisterError):
        regs.write(0x10, 0x1FF)
    with pytest.raises(RegisterError):
        regs.write(0x10, -1)


def test_register_address_out_of_range_raises():
    regs = RegisterMap()
    with pytest.raises(RegisterError):
        regs.read(0x100)


def test_register_block_read():
    regs = RegisterMap({0x10: 0x01, 0x11: 0x02, 0x12: 0x03})
    assert regs.read_block(0x10, 3) == [0x01, 0x02, 0x03]


def test_register_transactions_are_logged():
    regs = RegisterMap()
    regs.write(0x10, 0x07)
    regs.read(0x10)
    assert regs.transactions == [("write", 0x10, 0x07, True),
                                 ("read", 0x10, 0x07, True)]


# --- USB -------------------------------------------------------------------

def _usb():
    return UsbDevice(vendor_id=0x1234, product_id=0x0001, endpoints=[
        UsbEndpoint(1, Direction.IN, TransferType.BULK, 512),
        UsbEndpoint(2, Direction.OUT, TransferType.BULK, 512),
        UsbEndpoint(3, Direction.IN, TransferType.INTERRUPT, 64),
    ])


def test_usb_enumerate_requires_attach():
    with pytest.raises(UsbError):
        _usb().enumerate()


def test_usb_enumerate_lists_endpoints_after_attach():
    dev = _usb()
    dev.attach()
    assert len(dev.enumerate()) == 3


def test_usb_transfer_moves_bytes():
    dev = _usb()
    dev.attach()
    assert dev.transfer(1, Direction.IN, b"hello") == 5


def test_usb_transfer_wrong_direction_raises():
    dev = _usb()
    dev.attach()
    with pytest.raises(UsbError):
        dev.transfer(1, Direction.OUT, b"hello")


def test_usb_transfer_over_max_packet_raises():
    dev = _usb()
    dev.attach()
    with pytest.raises(UsbError):
        dev.transfer(3, Direction.IN, b"x" * 65)


def test_usb_transfer_unknown_endpoint_raises():
    dev = _usb()
    dev.attach()
    with pytest.raises(UsbError):
        dev.transfer(9, Direction.IN, b"x")


def test_usb_duplicate_endpoint_rejected():
    with pytest.raises(UsbError):
        UsbDevice(0x1234, 0x0001, endpoints=[
            UsbEndpoint(1, Direction.IN, TransferType.BULK, 512),
            UsbEndpoint(1, Direction.IN, TransferType.BULK, 512),
        ])


# --- OTA -------------------------------------------------------------------

def _ota_ok():
    image = b"firmware-v2" * 10
    return OtaUpdate(current_version="1.0.0",
                     expected_crc32=zlib.crc32(image)), image


def test_ota_happy_path_flips_version():
    ota, image = _ota_ok()
    ota.start()
    ota.download_chunk(image[:40])
    ota.download_chunk(image[40:])
    assert ota.verify() is True
    assert ota.state is OtaState.STAGED
    assert ota.apply("2.0.0") == "2.0.0"
    assert ota.state is OtaState.DONE


def test_ota_bad_checksum_keeps_old_version():
    _, image = _ota_ok()
    bad = OtaUpdate(current_version="1.0.0",
                    expected_crc32=zlib.crc32(b"something-else"))
    bad.start()
    bad.download_chunk(image)
    assert bad.verify() is False
    assert bad.state is OtaState.FAILED
    assert bad.rollback_version() == "1.0.0"


def test_ota_apply_before_verify_raises():
    ota, image = _ota_ok()
    ota.start()
    ota.download_chunk(image)
    with pytest.raises(ValueError):
        ota.apply("2.0.0")


def test_ota_download_before_start_raises():
    ota, _ = _ota_ok()
    with pytest.raises(ValueError):
        ota.download_chunk(b"x")


# --- Watchdog --------------------------------------------------------------

def test_watchdog_expires_after_timeout():
    wd = Watchdog(timeout_s=5.0)
    wd.pet(0.0)
    assert wd.expired(4.9) is False
    assert wd.expired(5.1) is True


def test_watchdog_pet_resets_timer():
    wd = Watchdog(timeout_s=5.0)
    wd.pet(0.0)
    wd.pet(4.0)
    assert wd.expired(8.0) is False
    assert wd.expired(9.1) is True


# --- Device ----------------------------------------------------------------

def test_device_tick_samples_temperature_deterministically():
    dev = EmbeddedDevice(device_id="cam-01")
    first = dev.tick(dt_s=1.0)
    second = dev.tick(dt_s=1.0)
    assert first[0].kind == "temperature"
    assert second[0].kind == "temperature"
    # Same seed + same time grid reproduces the same readings.
    dev2 = EmbeddedDevice(device_id="cam-01")
    assert dev2.tick(dt_s=1.0)[0].detail == first[0].detail


def test_device_stalled_loop_trips_watchdog_reset():
    dev = EmbeddedDevice(device_id="cam-02")
    dev.tick(dt_s=1.0)  # healthy, pets watchdog at t=1
    events = dev.tick(dt_s=6.0, pet_watchdog=False)  # stall past 5s timeout
    kinds = [e.kind for e in events]
    assert "watchdog_reset" in kinds
    assert dev.resets == 1


def test_device_healthy_loop_never_resets():
    dev = EmbeddedDevice(device_id="cam-03")
    for _ in range(20):
        dev.tick(dt_s=1.0)
    assert dev.resets == 0
    assert dev.health_report()["events"] == 20


def test_device_health_report_counts_traffic():
    dev = EmbeddedDevice(device_id="cam-04")
    dev.registers.write(0x10, 0x20)
    dev.usb.attach()
    dev.usb.transfer(1, Direction.IN, b"ping")
    dev.tick(dt_s=1.0)
    report = dev.health_report()
    assert report["register_transactions"] >= 2  # write + temp sample
    assert report["usb_transfers"] == 1
    assert report["device_id"] == "cam-04"


def test_device_events_are_dataclass_instances():
    dev = EmbeddedDevice(device_id="cam-05")
    events = dev.tick(dt_s=1.0)
    assert all(isinstance(e, DeviceEvent) for e in events)
    assert events[0].device_id == "cam-05"
