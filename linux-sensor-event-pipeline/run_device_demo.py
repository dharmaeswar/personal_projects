"""Device demo: one simulated camera-class embedded device runs a
healthy loop, then stalls (watchdog reset), then takes an OTA update.

Expected output: 10 healthy ticks with 0 resets, 1 watchdog reset
after the 6 s stall, OTA verify passes and the version flips 1.0.0 ->
2.0.0, and a bad image is rejected with the old version kept.
"""

import zlib

from linux_sensor.device import (
    Direction,
    EmbeddedDevice,
    OtaUpdate,
)


def main() -> None:
    dev = EmbeddedDevice(device_id="cam-01")
    for _ in range(10):
        dev.tick(dt_s=1.0)
    print(f"healthy ticks: 10, resets: {dev.resets}")

    # Stalled loop: no watchdog pet for 6 s (timeout is 5 s).
    stalled = dev.tick(dt_s=6.0, pet_watchdog=False)
    for ev in stalled:
        print(f"[{ev.timestamp:.0f}s] {ev.kind}: {ev.detail}")
    print(f"resets after stall: {dev.resets}")

    # USB: enumerate and move one bulk packet.
    dev.usb.attach()
    eps = dev.usb.enumerate()
    print(f"USB endpoints enumerated: {len(eps)}")
    moved = dev.usb.transfer(1, Direction.IN, b"frame-header")
    print(f"USB bulk IN transfer: {moved} bytes")

    # OTA: good image applies, bad image is rejected.
    image = b"firmware-v2" * 10
    ota = OtaUpdate(current_version="1.0.0",
                    expected_crc32=zlib.crc32(image))
    ota.start()
    ota.download_chunk(image)
    print(f"OTA verify (good image): {ota.verify()}")
    print(f"OTA apply: version {ota.apply('2.0.0')}")

    bad = OtaUpdate(current_version="1.0.0",
                    expected_crc32=zlib.crc32(b"something-else"))
    bad.start()
    bad.download_chunk(image)
    print(f"OTA verify (bad image): {bad.verify()}")
    print(f"OTA rollback version: {bad.rollback_version()}")

    print(f"health: {dev.health_report()}")


if __name__ == "__main__":
    main()
