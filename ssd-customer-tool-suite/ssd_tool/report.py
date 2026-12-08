"""Pass/fail reports: the host tool's JSON and CSV summaries.

A validation run produces one `ValidationReport` per drive: the drive
identity, every OCP check result, and an overall verdict. The JSON form
is the machine-readable record a support engineer files with a case;
the CSV form is the one-line-per-check summary a spreadsheet or a
release dashboard consumes. Both are built from the same results, so
they can never disagree.
"""

from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass, field

from .device import Device
from .ocp import CheckResult, run_checks


@dataclass
class ValidationReport:
    model: str
    serial: str
    firmware: str
    controller_type: str
    results: list[CheckResult] = field(default_factory=list)

    @property
    def verdict(self) -> str:
        if any(r.severity == "FAIL" for r in self.results):
            return "FAIL"
        if any(r.severity == "WARN" for r in self.results):
            return "WARN"
        return "PASS"

    @property
    def counts(self) -> dict:
        out = {"PASS": 0, "WARN": 0, "FAIL": 0}
        for result in self.results:
            out[result.severity] += 1
        return out

    def to_dict(self) -> dict:
        return {
            "model": self.model,
            "serial": self.serial,
            "firmware": self.firmware,
            "controller_type": self.controller_type,
            "verdict": self.verdict,
            "counts": self.counts,
            "checks": [
                {
                    "check": r.check_id,
                    "severity": r.severity,
                    "measured": r.measured,
                    "threshold": r.threshold,
                    "message": r.message,
                }
                for r in self.results
            ],
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2) + "\n"

    def to_csv(self) -> str:
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["model", "serial", "check", "severity",
                         "measured", "threshold", "message"])
        for result in self.results:
            writer.writerow([self.model, self.serial, result.check_id,
                             result.severity, result.measured,
                             result.threshold, result.message])
        return buf.getvalue()


def validate_device(device: Device) -> ValidationReport:
    """Run the OCP checks for one drive and build its report."""
    return ValidationReport(
        model=device.model,
        serial=device.identify.serial_number,
        firmware=device.identify.firmware_revision,
        controller_type=device.identify.controller_type,
        results=run_checks(device),
    )


def release_gate(report: ValidationReport) -> tuple[bool, str]:
    """Decide whether a tool release may ship to customers.

    The gate blocks on any FAIL and lists the failing checks; a WARN-only
    report ships with the warnings attached. Returns (may_ship, reason).
    """
    failing = [r.check_id for r in report.results if r.severity == "FAIL"]
    if failing:
        return False, ("release blocked: failing checks: " + ", ".join(failing))
    warnings = [r.check_id for r in report.results if r.severity == "WARN"]
    if warnings:
        return True, ("release allowed with warnings: " + ", ".join(warnings))
    return True, "release allowed: all checks passed"
