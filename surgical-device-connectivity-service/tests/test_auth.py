import time

import pytest

from connectivity.auth import AuthError, TokenService


@pytest.fixture
def tokens():
    service = TokenService("test-secret")
    service.register_client("gateway", "gateway-secret",
                            ["devices:read", "telemetry:write"])
    return service


def test_client_credentials_grant(tokens):
    assert tokens.authenticate_client("gateway", "gateway-secret") is True
    assert tokens.authenticate_client("gateway", "wrong-secret") is False
    assert tokens.authenticate_client("unknown", "gateway-secret") is False


def test_token_verifies_and_carries_scopes(tokens):
    token = tokens.issue_token("gateway", ["devices:read", "telemetry:write"])
    claims = tokens.verify_token(token, "telemetry:write")
    assert claims["sub"] == "gateway"
    assert claims["scope"] == "devices:read telemetry:write"


def test_token_rejected_without_required_scope(tokens):
    token = tokens.issue_token("gateway", ["devices:read"])
    with pytest.raises(AuthError, match="missing scope"):
        tokens.verify_token(token, "telemetry:write")


def test_expired_token_rejected(tokens):
    token = tokens.issue_token("gateway", ["devices:read"], ttl=-10)
    with pytest.raises(AuthError, match="expired"):
        tokens.verify_token(token)


def test_tampered_token_rejected(tokens):
    token = tokens.issue_token("gateway", ["devices:read"])
    header, payload, signature = token.split(".")
    tampered = header + "." + payload[:-2] + "AA" + "." + signature
    with pytest.raises(AuthError):
        tokens.verify_token(tampered)


def test_revoked_token_rejected(tokens):
    token = tokens.issue_token("gateway", ["devices:read"])
    tokens.revoke(token)
    with pytest.raises(AuthError, match="revoked"):
        tokens.verify_token(token)


def test_malformed_token_rejected(tokens):
    with pytest.raises(AuthError, match="malformed"):
        tokens.verify_token("not-a-token")
