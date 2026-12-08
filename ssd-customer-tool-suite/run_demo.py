"""End-to-end demo: validate both fixture drives and print the reports."""
from ssd_tool.device import load_device
from ssd_tool.report import release_gate, validate_device

for fixture in ("fixtures/healthy_client_drive.json",
                "fixtures/failing_enterprise_drive.json"):
    device = load_device(fixture)
    report = validate_device(device)
    may_ship, reason = release_gate(report)
    print(f"== {device.model} ({device.identify.serial_number}) ==")
    print(report.to_json(), end="")
    print(f"release gate: {reason}\n")
