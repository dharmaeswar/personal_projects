"""Demo: provision a synthetic edge fleet across two sites.

Run: python3 run_edge_provisioning_demo.py
Prints: wave split, per-device provisioning result, and a summary.
"""

from fleet.edge_provisioning import EdgeDevice, EdgeProvisioner, OSImage

IMAGES = {
    "ARM": OSImage("uwc-edge", "1.4.0", "ARM", "yocto", 512),
    "x86": OSImage("uwc-edge", "1.4.0", "x86", "mkosi", 640),
    "NVIDIA-GPU": OSImage("uwc-edge-gpu", "1.4.0", "NVIDIA-GPU", "yocto", 1024),
    "embedded": OSImage("uwc-edge-lite", "1.4.0", "embedded", "yocto", 256),
}


def build_provisioner():
    provisioner = EdgeProvisioner(canary_percent=25)
    devices = [
        ("EDGE-101", "ARM", "AUS-1"),
        ("EDGE-102", "ARM", "AUS-1"),
        ("EDGE-103", "x86", "AUS-1"),
        ("EDGE-104", "NVIDIA-GPU", "AUS-1"),
        ("EDGE-105", "ARM", "AUS-2"),
        ("EDGE-106", "embedded", "AUS-2"),
        ("EDGE-107", "x86", "AUS-2"),
        ("EDGE-108", "ARM", "AUS-2"),
    ]
    for serial, hardware, site in devices:
        device = EdgeDevice(serial, hardware, site)
        device.assign_image(IMAGES[hardware])
        provisioner.add(device)
    # One device reports degraded disk I/O before its health check.
    provisioner.get("EDGE-106").disk_io_degraded = True
    return provisioner


def provision_all(provisioner, serials):
    for serial in serials:
        while True:
            device = provisioner.get(serial)
            if device.stage in ("ready", "failed"):
                break
            provisioner.advance(serial, minutes=2)


def main():
    provisioner = build_provisioner()
    canary, rest = provisioner.wave_devices()
    print(f"Canary wave ({len(canary)} devices): "
          + ", ".join(d.serial for d in canary))
    provision_all(provisioner, [d.serial for d in canary])
    print(f"Rest of fleet ({len(rest)} devices): "
          + ", ".join(d.serial for d in rest))
    provision_all(provisioner, [d.serial for d in rest])
    for serial in sorted(provisioner._devices):
        device = provisioner.get(serial)
        print(f"{serial} {device.hardware} {device.site}: {device.stage} "
              f"in {device.provision_minutes} min")
    print("Needs attention: "
          + ", ".join(d.serial for d in provisioner.needs_attention()))
    print(f"Summary: {provisioner.summary()}")


if __name__ == "__main__":
    main()
