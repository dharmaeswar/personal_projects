import copy

from ssd_tool.device import parse_device
from ssd_tool.ocp import run_checks
from test_device import HEALTHY


def _device(**health_overrides):
    raw = copy.deepcopy(HEALTHY)
    raw["health"].update(health_overrides)
    return parse_device(raw)


def _severities(device):
    return {r.check_id: r.severity for r in run_checks(device)}


def test_healthy_drive_all_pass():
    assert all(s == "PASS" for s in _severities(_device()).values())


def test_critical_warning_fails():
    assert _severities(_device(critical_warning=2))["critical-warning"] == "FAIL"


def test_hot_client_drive_warns():
    # 348 K = 75 C: above the 70 C client warning band, below critical.
    assert _severities(_device(temperature_kelvin=348))["temperature"] == "WARN"


def test_critical_temperature_fails():
    assert _severities(_device(temperature_kelvin=353))["temperature"] == "FAIL"


def test_enterprise_temperature_band_is_tighter():
    raw = copy.deepcopy(HEALTHY)
    raw["identify"]["controller_type"] = "Enterprise"
    raw["health"]["temperature_kelvin"] = 341  # 68 C
    assert _severities(parse_device(raw))["temperature"] == "WARN"


def test_percentage_used_warns_then_fails():
    assert _severities(_device(percentage_used=97))["percentage-used"] == "WARN"
    assert _severities(_device(percentage_used=100))["percentage-used"] == "FAIL"


def test_media_errors_fail():
    assert _severities(_device(media_errors=3))["media-errors"] == "FAIL"


def test_spare_below_threshold_fails():
    device = _device(available_spare_percent=8,
                     available_spare_threshold_percent=10)
    assert _severities(device)["available-spare"] == "FAIL"


def test_frequent_unsafe_shutdowns_warn():
    device = _device(power_cycles=100, unsafe_shutdowns=9)
    assert _severities(device)["unsafe-shutdowns"] == "WARN"


def test_ocp_endurance_missing_is_pass():
    assert _severities(_device())["ocp-endurance"] == "PASS"


def test_ocp_endurance_low_fails():
    raw = copy.deepcopy(HEALTHY)
    raw["ocp_smart"] = {"endurance_group_remaining_percent": 3}
    assert _severities(parse_device(raw))["ocp-endurance"] == "FAIL"


def test_failing_fixture_has_multiple_fails():
    from ssd_tool.device import load_device
    device = load_device("fixtures/failing_enterprise_drive.json")
    severities = _severities(device)
    assert severities["temperature"] == "FAIL"
    assert severities["media-errors"] == "FAIL"
    assert severities["percentage-used"] == "WARN"
    assert severities["ocp-endurance"] == "FAIL"
