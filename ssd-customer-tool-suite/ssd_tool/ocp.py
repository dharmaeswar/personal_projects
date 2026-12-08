"""OCP 2.x spec checks: pass / warn / fail rules for a drive's health.

Each check reads one field of the SMART / Health log (plus the optional
OCP SMART fields) and compares it with the threshold the OCP Datacenter
NVMe SSD Specification publishes for that field. A check returns a
`CheckResult` with a stable id, a severity, the measured value, the
threshold it was judged against, and a plain-language message, so the
report and the release gate can both consume the same results.
"""

from __future__ import annotations

from dataclasses import dataclass

from .device import Device

# OCP 2.x thresholds used by the checks. Values are the spec's published
# warning limits for datacenter SSDs; enterprise drives use the tighter
# temperature band, client drives the looser one.
TEMP_WARNING_C = 70
TEMP_CRITICAL_C = 80
TEMP_WARNING_ENTERPRISE_C = 65
SPARE_MIN_PERCENT = 10
MAX_MEDIA_ERRORS_WARN = 0
MAX_UNSAFE_SHUTDOWN_RATIO = 0.05  # unsafe shutdowns / power cycles
MIN_OCP_ENDURANCE_REMAINING = 5  # percent, OCP "percentage used" headroom


@dataclass
class CheckResult:
    check_id: str
    severity: str  # "PASS", "WARN", "FAIL"
    measured: str
    threshold: str
    message: str

    @property
    def failed(self) -> bool:
        return self.severity == "FAIL"


def check_critical_warning(device: Device) -> CheckResult:
    value = device.health.critical_warning
    if value == 0:
        return CheckResult("critical-warning", "PASS", f"0x{value:02x}",
                           "0x00", "No critical warning bits are set.")
    return CheckResult("critical-warning", "FAIL", f"0x{value:02x}",
                       "0x00", "Critical warning bits are set; the drive reports a fault.")


def check_temperature(device: Device) -> CheckResult:
    temp = device.temperature_celsius
    limit = TEMP_WARNING_ENTERPRISE_C if device.is_enterprise else TEMP_WARNING_C
    if temp >= TEMP_CRITICAL_C:
        return CheckResult("temperature", "FAIL", f"{temp} C",
                           f"< {TEMP_CRITICAL_C} C critical",
                           "Drive is at or above the critical temperature.")
    if temp >= limit:
        return CheckResult("temperature", "WARN", f"{temp} C",
                           f"< {limit} C warning",
                           "Drive is above the warning temperature; check cooling.")
    return CheckResult("temperature", "PASS", f"{temp} C",
                       f"< {limit} C warning", "Temperature is inside the normal band.")


def check_percentage_used(device: Device) -> CheckResult:
    used = device.health.percentage_used
    if used >= 100:
        return CheckResult("percentage-used", "FAIL", f"{used}%",
                           "< 100%", "Rated endurance is fully consumed.")
    if used >= 95:
        return CheckResult("percentage-used", "WARN", f"{used}%",
                           "< 95%", "Rated endurance is nearly consumed.")
    return CheckResult("percentage-used", "PASS", f"{used}%",
                       "< 95%", "Endurance headroom is healthy.")


def check_media_errors(device: Device) -> CheckResult:
    errors = device.health.media_errors
    if errors > MAX_MEDIA_ERRORS_WARN:
        return CheckResult("media-errors", "FAIL", str(errors), "0",
                           "Media errors are present; the media is degrading.")
    return CheckResult("media-errors", "PASS", "0", "0",
                       "No media errors recorded.")


def check_available_spare(device: Device) -> CheckResult:
    spare = device.health.available_spare_percent
    floor = device.health.available_spare_threshold_percent
    if spare < floor:
        return CheckResult("available-spare", "FAIL", f"{spare}%",
                           f">= {floor}%", "Available spare is below its threshold.")
    if spare <= max(floor, SPARE_MIN_PERCENT):
        return CheckResult("available-spare", "WARN", f"{spare}%",
                           f"> {floor}%", "Available spare is close to its threshold.")
    return CheckResult("available-spare", "PASS", f"{spare}%",
                       f"> {floor}%", "Available spare is healthy.")


def check_unsafe_shutdowns(device: Device) -> CheckResult:
    cycles = device.health.power_cycles
    unsafe = device.health.unsafe_shutdowns
    ratio = (unsafe / cycles) if cycles else 0.0
    if ratio > MAX_UNSAFE_SHUTDOWN_RATIO:
        return CheckResult("unsafe-shutdowns", "WARN",
                           f"{unsafe} of {cycles} cycles ({ratio:.1%})",
                           f"<= {MAX_UNSAFE_SHUTDOWN_RATIO:.0%}",
                           "Unsafe shutdowns are frequent; power-loss protection may be weak.")
    return CheckResult("unsafe-shutdowns", "PASS",
                       f"{unsafe} of {cycles} cycles ({ratio:.1%})",
                       f"<= {MAX_UNSAFE_SHUTDOWN_RATIO:.0%}",
                       "Unsafe shutdown rate is inside the normal band.")


def check_ocp_endurance(device: Device) -> CheckResult:
    """OCP SMART: endurance-group remaining life, when the fixture has it."""
    remaining = device.ocp_smart.get("endurance_group_remaining_percent")
    if remaining is None:
        return CheckResult("ocp-endurance", "PASS", "not reported", "n/a",
                           "Drive does not report OCP endurance-group life.")
    if not isinstance(remaining, int) or remaining < 0:
        return CheckResult("ocp-endurance", "FAIL", str(remaining),
                           "0-100", "OCP endurance-group value is invalid.")
    if remaining < MIN_OCP_ENDURANCE_REMAINING:
        return CheckResult("ocp-endurance", "FAIL", f"{remaining}%",
                           f">= {MIN_OCP_ENDURANCE_REMAINING}%",
                           "OCP endurance-group life is nearly exhausted.")
    return CheckResult("ocp-endurance", "PASS", f"{remaining}%",
                       f">= {MIN_OCP_ENDURANCE_REMAINING}%",
                       "OCP endurance-group life is healthy.")


ALL_CHECKS = (
    check_critical_warning,
    check_temperature,
    check_percentage_used,
    check_media_errors,
    check_available_spare,
    check_unsafe_shutdowns,
    check_ocp_endurance,
)


def run_checks(device: Device) -> list[CheckResult]:
    """Run every OCP check and return the results in a stable order."""
    return [check(device) for check in ALL_CHECKS]
