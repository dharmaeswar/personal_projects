import pytest
from iam_platform.identity_migration import MigrationRegister


def reg():
    r = MigrationRegister()
    r.inventory("crew-portal", "/crew", "saml", "ops", can_change=True)
    r.inventory("legacy-billing", "/billing", "header", "finance", can_change=False)
    return r


def test_inventory_and_duplicate():
    r = reg()
    assert len(r.apps) == 2
    with pytest.raises(ValueError):
        r.inventory("crew-portal", "/x", "saml", "ops")


def test_bad_protocol_and_owner():
    r = MigrationRegister()
    with pytest.raises(ValueError):
        r.inventory("a", "/a", "kerberos", "ops")
    with pytest.raises(ValueError):
        r.inventory("a", "/a", "saml", "")


def test_register_changeable_no_gateway():
    r = reg(); app = r.register_in_entra("crew-portal")
    assert app.entra_app_id and app.gateway_config is None
    with pytest.raises(ValueError):
        r.register_in_entra("crew-portal")


def test_gateway_for_unchanged_app_strips_headers():
    r = reg(); app = r.register_in_entra("legacy-billing")
    assert app.gateway_config["strip_inbound_identity_headers"] is True
    assert app.gateway_config["upstream_auth"] == "entra-oidc"


def test_test_before_register_rejected():
    r = reg()
    with pytest.raises(ValueError):
        r.record_test("crew-portal", "validation", True)


def test_cutover_requires_all_test_kinds():
    r = reg(); r.register_in_entra("crew-portal")
    r.record_test("crew-portal", "validation", True)
    assert not r.cutover_ready("crew-portal")
    r.record_test("crew-portal", "failover", True)
    r.record_test("crew-portal", "backup_restore", True)
    assert r.cutover_ready("crew-portal")


def test_failed_validation_blocks_migration():
    r = reg(); r.register_in_entra("crew-portal")
    r.record_test("crew-portal", "validation", False)
    r.record_test("crew-portal", "failover", True)
    r.record_test("crew-portal", "backup_restore", True)
    assert not r.apps["crew-portal"].migrated
    assert not r.cutover_ready("crew-portal")


def test_mfa_retire_requires_passkey_or_yubikey():
    r = reg(); r.enroll_mfa("u1", "legacy_token")
    with pytest.raises(ValueError):
        r.retire_legacy_mfa("u1")
    r.enroll_mfa("u1", "passkey"); r.retire_legacy_mfa("u1")
    assert r.mfa["u1"] == {"passkey"}


def test_progress_report():
    r = reg()
    p = r.progress()
    assert p["total"] == 2 and p["cutover_ready"] == 0
    assert set(p["remaining"]) == {"crew-portal", "legacy-billing"}
