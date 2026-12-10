"""Tests for the CX telemetry / lifecycle-insights module (Cisco 2031267)."""

import json
import threading
import urllib.error
import urllib.request
from datetime import date

import pytest

from payments_api.app import create_server
from payments_api.cx_telemetry import CxStore, validate_device, validate_telemetry
from payments_api.models import ValidationError

TODAY = date(2026, 12, 10)


def _device(**overrides):
    fields = {
        "device_id": "edge-router-01",
        "model": "Catalyst 9300",
        "site": "Austin HQ",
        "software_version": "17.9.4",
        "recommended_version": "17.12.1",
        "lifecycle_end_date": "2027-03-01",
    }
    fields.update(overrides)
    return fields


def _sample(**overrides):
    fields = {
        "cpu_pct": 40,
        "memory_pct": 55,
        "interface_errors": 0,
        "latency_ms": 12,
        "config_format": "yaml",
        "config_text": "hostname: edge-router-01\nversion: 17.9.4\n",
    }
    fields.update(overrides)
    return fields


class TestValidation:
    def test_valid_device(self):
        assert validate_device(_device())["device_id"] == "edge-router-01"

    def test_bad_device_id_rejected(self):
        with pytest.raises(ValidationError):
            validate_device(_device(device_id="x!"))

    def test_bad_version_rejected(self):
        with pytest.raises(ValidationError):
            validate_device(_device(software_version="17.9"))

    def test_bad_lifecycle_date_rejected(self):
        with pytest.raises(ValidationError):
            validate_device(_device(lifecycle_end_date="March 2027"))

    def test_cpu_out_of_range_rejected(self):
        with pytest.raises(ValidationError):
            validate_telemetry(_sample(cpu_pct=140))

    def test_negative_errors_rejected(self):
        with pytest.raises(ValidationError):
            validate_telemetry(_sample(interface_errors=-1))

    def test_bad_config_format_rejected(self):
        with pytest.raises(ValidationError):
            validate_telemetry(_sample(config_format="xml"))

    def test_hostname_parsed_from_yaml_config(self):
        assert validate_telemetry(_sample())["hostname"] == "edge-router-01"

    def test_hostname_absent_is_none(self):
        assert validate_telemetry(_sample(config_text=""))["hostname"] is None


class TestInsights:
    def _store_with(self, sample=None, **device_overrides):
        store = CxStore()
        store.register_device(validate_device(_device(**device_overrides)))
        if sample is not None:
            store.ingest_telemetry("edge-router-01", validate_telemetry(sample))
        return store

    def test_healthy_device_scores_100(self):
        store = self._store_with(_sample())
        insight = store.insights("edge-router-01", today=TODAY)
        assert insight["health_score"] == 100
        assert insight["status"] == "healthy"
        assert insight["findings"] == []

    def test_critical_device_queues_support_case_once(self):
        store = self._store_with(
            _sample(cpu_pct=95, memory_pct=93, interface_errors=240, latency_ms=320)
        )
        first = store.insights("edge-router-01", today=TODAY)
        second = store.insights("edge-router-01", today=TODAY)
        assert first["status"] == "critical"
        actions = [a["action"] for a in second["automation_actions"]]
        assert actions.count("open_support_case") == 1

    def test_upgrade_and_refresh_actions(self):
        store = self._store_with(_sample())
        insight = store.insights("edge-router-01", today=TODAY)
        assert insight["upgrade_available"] is True
        assert insight["days_to_lifecycle_end"] == 81
        actions = {a["action"] for a in insight["automation_actions"]}
        assert actions == {"schedule_upgrade", "plan_refresh"}

    def test_no_upgrade_when_current_and_long_lifecycle(self):
        store = self._store_with(
            _sample(),
            software_version="17.12.1",
            lifecycle_end_date="2030-01-01",
        )
        insight = store.insights("edge-router-01", today=TODAY)
        assert insight["upgrade_available"] is False
        assert insight["automation_actions"] == []

    def test_duplicate_device_rejected(self):
        store = self._store_with()
        with pytest.raises(ValidationError):
            store.register_device(validate_device(_device()))

    def test_telemetry_for_unknown_device_rejected(self):
        store = CxStore()
        with pytest.raises(ValidationError):
            store.ingest_telemetry("ghost-01", validate_telemetry(_sample()))

    def test_unknown_device_insights_none(self):
        assert CxStore().insights("ghost-01", today=TODAY) is None

    def test_fleet_summary_counts_statuses(self):
        store = self._store_with(_sample())
        store.register_device(validate_device(_device(device_id="edge-router-02")))
        store.ingest_telemetry(
            "edge-router-02",
            validate_telemetry(_sample(cpu_pct=99, memory_pct=99, interface_errors=500)),
        )
        summary = store.fleet_summary(today=TODAY)
        assert summary == {"devices": 2, "healthy": 1, "degraded": 0, "critical": 1}


class TestHttp:
    @pytest.fixture()
    def base(self):
        server = create_server(port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        yield f"http://127.0.0.1:{server.server_address[1]}"
        server.shutdown()

    def _call(self, base, method, path, body=None):
        request = urllib.request.Request(
            base + path,
            method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def test_register_ingest_insights_round_trip(self, base):
        status, _ = self._call(base, "POST", "/v1/cx/devices", _device())
        assert status == 201
        status, sample = self._call(
            base, "POST", "/v1/cx/devices/edge-router-01/telemetry", _sample(cpu_pct=96)
        )
        assert status == 201
        assert sample["hostname"] == "edge-router-01"
        status, insight = self._call(base, "GET", "/v1/cx/devices/edge-router-01/insights")
        assert status == 200
        assert "cpu_saturated" in insight["findings"]
        status, summary = self._call(base, "GET", "/v1/cx/fleet/summary")
        assert status == 200
        assert summary["devices"] == 1

    def test_unknown_device_insights_404(self, base):
        status, _ = self._call(base, "GET", "/v1/cx/devices/ghost-01/insights")
        assert status == 404

    def test_invalid_telemetry_400(self, base):
        self._call(base, "POST", "/v1/cx/devices", _device())
        status, _ = self._call(
            base, "POST", "/v1/cx/devices/edge-router-01/telemetry", _sample(cpu_pct=900)
        )
        assert status == 400
