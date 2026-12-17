from trust_infra.authz import Authorizer


def test_granted_read():
    auth = Authorizer()
    assert auth.allowed("checkout-api", "read", "payments/db-password")
    assert auth.allowed("payments-worker", "read", "payments/api-key")


def test_deny_by_default():
    auth = Authorizer()
    assert not auth.allowed("checkout-api", "read", "shared/admin-key")
    assert not auth.allowed("unknown-service", "read", "payments/db-password")
    assert not auth.allowed("checkout-api", "rotate", "payments/db-password")
    assert not auth.allowed("checkout-api", "read", "")


def test_operator_has_full_scope():
    auth = Authorizer()
    assert auth.allowed("trust-operator", "revoke", "anything/at-all")


def test_wildcard_does_not_cross_slash_boundary_unexpectedly():
    # fnmatch "*" crosses "/" too; a scoped pattern must still match exactly.
    auth = Authorizer()
    assert auth.allowed("oncall-tooling", "read", "shared/pager-key")
    assert not auth.allowed("oncall-tooling", "read", "payments/db-password")


def test_added_policy_grants_access():
    auth = Authorizer()
    assert not auth.allowed("fraud-svc", "read", "fraud/model-key")
    auth.add_policy("fraud-svc", ["read"], ["fraud/*"])
    assert auth.allowed("fraud-svc", "read", "fraud/model-key")


def test_check_explains_denial():
    auth = Authorizer()
    decision = auth.check("checkout-api", "read", "shared/admin-key")
    assert decision["allowed"] is False
    assert "deny by default" in decision["reason"]
