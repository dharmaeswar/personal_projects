import pytest

from platform_copilot.provision import Platform, ProvisionError


def test_clean_request_applies():
    platform = Platform()
    result = platform.request("req-1", "vpc")
    assert result["status"] == "applied"
    assert result["evaluation"]["passed"] is True
    assert platform.get_state("req-1")["module"] == "vpc"


def test_blocked_request_is_not_applied():
    platform = Platform()
    result = platform.request("req-2", "s3-private-bucket", inputs={"block_public_access": False})
    assert result["status"] == "blocked"
    assert result["evaluation"]["passed"] is False
    assert platform.get_state("req-2") is None


def test_audit_log_records_both_decisions():
    platform = Platform()
    platform.request("req-1", "vpc")
    platform.request("req-2", "rds-postgres", inputs={"backup_retention_days": 1})
    decisions = [entry["decision"] for entry in platform.audit()]
    assert decisions == ["applied", "blocked"]
    assert all(entry["timestamp"] for entry in platform.audit())


def test_duplicate_request_id_rejected():
    platform = Platform()
    platform.request("req-1", "vpc")
    with pytest.raises(ProvisionError):
        platform.request("req-1", "vpc")


def test_unknown_module_raises():
    platform = Platform()
    with pytest.raises(ValueError):
        platform.request("req-1", "not-a-module")


def test_state_is_isolated_between_platforms():
    first = Platform()
    first.request("req-1", "vpc")
    second = Platform()
    assert second.get_state("req-1") is None
    assert second.audit() == []
