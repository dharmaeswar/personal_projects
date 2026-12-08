"""Host tool CLI: identify, health, validate, release-gate.

Commands mirror what a Customer Tool App does on Windows or Linux:
`identify` prints the drive's NVMe Identify Controller data, `health`
prints the SMART / Health log, `validate` runs the OCP checks and writes
a JSON or CSV pass/fail report, and `release-gate` answers whether the
current tool build may ship to customers for this drive.
"""

from __future__ import annotations

import argparse
import json
import sys

from .device import DeviceLoadError, load_device
from .report import release_gate, validate_device


def _cmd_identify(device, args) -> int:
    ident = device.identify
    info = {
        "model": ident.model_number,
        "serial": ident.serial_number,
        "firmware": ident.firmware_revision,
        "capacity_bytes": ident.capacity_bytes,
        "namespaces": ident.namespaces,
        "pci_vendor_id": ident.pci_vendor_id,
        "controller_type": ident.controller_type,
    }
    print(json.dumps(info, indent=2))
    return 0


def _cmd_health(device, args) -> int:
    health = device.health
    info = {
        "temperature_celsius": device.temperature_celsius,
        "percentage_used": health.percentage_used,
        "media_errors": health.media_errors,
        "power_on_hours": health.power_on_hours,
        "power_cycles": health.power_cycles,
        "unsafe_shutdowns": health.unsafe_shutdowns,
        "available_spare_percent": health.available_spare_percent,
        "data_units_read": health.data_units_read,
        "data_units_written": health.data_units_written,
        "critical_warning": health.critical_warning,
    }
    print(json.dumps(info, indent=2))
    return 0


def _cmd_validate(device, args) -> int:
    report = validate_device(device)
    text = report.to_csv() if args.format == "csv" else report.to_json()
    if args.output:
        with open(args.output, "w", encoding="utf-8") as handle:
            handle.write(text)
    else:
        print(text, end="")
    print(f"verdict: {report.verdict} "
          f"({report.counts['PASS']} pass, {report.counts['WARN']} warn, "
          f"{report.counts['FAIL']} fail)", file=sys.stderr)
    return 0 if report.verdict != "FAIL" else 1


def _cmd_release_gate(device, args) -> int:
    report = validate_device(device)
    may_ship, reason = release_gate(report)
    print(reason)
    return 0 if may_ship else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ssd-tool",
        description="Host-level customer tool for SanDisk Client and Enterprise SSDs.")
    parser.add_argument("--device", required=True,
                        help="path to a device fixture JSON file")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("identify", help="print NVMe Identify Controller data")
    sub.add_parser("health", help="print the SMART / Health log")
    validate = sub.add_parser("validate", help="run OCP checks and write a report")
    validate.add_argument("--format", choices=("json", "csv"), default="json")
    validate.add_argument("--output", help="write the report to this file")
    sub.add_parser("release-gate", help="decide whether the release may ship")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        device = load_device(args.device)
    except DeviceLoadError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    handlers = {
        "identify": _cmd_identify,
        "health": _cmd_health,
        "validate": _cmd_validate,
        "release-gate": _cmd_release_gate,
    }
    return handlers[args.command](device, args)


if __name__ == "__main__":
    raise SystemExit(main())
