import pytest

from oversight_console.sovereign_ai import (
    Asset, ModelEntry, Principal, SovereignPlatform, seeded_platform,
)

DEV = Principal("dev-1", "developer", "restricted", "us-east")
VIEWER = Principal("view-1", "viewer", "public", "us-east")
ADMIN = Principal("admin-1", "admin", "restricted", "us-east")
EU_DEV = Principal("dev-eu", "developer", "restricted", "eu-west")


def test_seeded_dashboard_payload():
    payload = seeded_platform().dashboard_payload(DEV)
    assert len(payload["models"]) == 3
    # us-east + restricted sees both us-east assets, not the eu-west one
    assert {a["asset_id"] for a in payload["visible_assets"]} == {"img-001", "sat-001"}


def test_clearance_and_residency_deny_by_default():
    p = seeded_platform()
    assert p.can_invoke(VIEWER, "vision-1", "image") == (False, "insufficient clearance")
    assert p.can_invoke(DEV, "audio-1", "audio") == (False, "data residency mismatch")
    assert p.can_invoke(EU_DEV, "audio-1", "audio") == (True, "allowed")


def test_modality_and_unknown_model():
    p = seeded_platform()
    assert p.can_invoke(DEV, "vision-1", "audio")[0] is False
    assert p.can_invoke(DEV, "nope", "text") == (False, "unknown model")


def test_invoke_denied_raises_and_audits():
    p = seeded_platform()
    before = len(p.audit)
    with pytest.raises(PermissionError):
        p.invoke(VIEWER, "agent-1", "text", latency_ms=100)
    assert len(p.audit) == before + 1
    assert p.audit[-1]["allowed"] is False


def test_admin_only_status_change_blocks_invocation():
    p = seeded_platform()
    with pytest.raises(PermissionError):
        p.set_status(DEV, "vision-1", "disabled")
    p.set_status(ADMIN, "vision-1", "disabled")
    assert p.can_invoke(DEV, "vision-1", "image") == (False, "model is disabled")


def test_model_health_alerts():
    p = SovereignPlatform()
    p.register_model(ModelEntry("m1", "M", "1", ("text",), "us-east", "public"))
    for i in range(10):
        p.invoke(VIEWER, "m1", "text", latency_ms=3000, ok=i > 1, cost_usd=0.02)
    health = p.model_health("m1")
    assert health["calls"] == 10
    assert health["error_rate"] == 0.2
    assert "error_rate_above_5pct" in health["alerts"]
    assert "p95_latency_above_2000ms" in health["alerts"]
    assert health["cost_usd"] == 0.2


def test_validation_errors():
    with pytest.raises(ValueError):
        ModelEntry("x", "X", "1", ("smell",), "us-east", "public")
    with pytest.raises(ValueError):
        Asset("a", "image", "us-east", "internal", 0)
    with pytest.raises(ValueError):
        Principal("u", "superuser", "public", "us-east")
    p = seeded_platform()
    with pytest.raises(ValueError):
        p.register_model(ModelEntry("vision-1", "Dup", "1", ("text",),
                                    "us-east", "public"))
