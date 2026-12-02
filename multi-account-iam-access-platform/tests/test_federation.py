import os
import sys
from datetime import datetime, timedelta, timezone

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from iam_platform.federation import (
    IdentityProvider,
    RoleTrustPolicy,
    SCIMDirectory,
    assume_role_with_federation,
)

NOW = datetime(2026, 12, 2, 14, 0, tzinfo=timezone.utc)
IDP = IdentityProvider("corp-okta", "SAML", "https://corp.example.local/saml",
                       "platform-access")
TRUST = RoleTrustPolicy("arn:aws:iam::100000000001:role/PlatformAdmin",
                        ["https://corp.example.local/saml"], ["platform-eng"],
                        max_session_minutes=60)


def _assertion(**overrides):
    base = {"iss": IDP.issuer, "aud": IDP.audience, "sub": "eng-ana",
            "groups": ["platform-eng"],
            "exp": int(NOW.timestamp()) + 3600}
    base.update(overrides)
    return base


def test_federation_returns_temporary_session():
    session = assume_role_with_federation(IDP, _assertion(), TRUST, now=NOW)
    assert session.principal == "eng-ana"
    assert session.role_arn == TRUST.role_arn
    assert session.access_key_id.startswith("ASIA")
    assert session.expires_at == NOW + timedelta(hours=1)


def test_session_minutes_capped_at_trust_max():
    session = assume_role_with_federation(
        IDP, _assertion(session_minutes=480), TRUST, now=NOW)
    assert (session.expires_at - NOW).total_seconds() == 3600


def test_untrusted_idp_rejected():
    bad = IdentityProvider("evil", "SAML", "https://evil.example/saml", "platform-access",
                           trusted=False)
    with pytest.raises(ValueError, match="not trusted"):
        assume_role_with_federation(bad, _assertion(iss=bad.issuer), TRUST, now=NOW)


def test_wrong_issuer_rejected():
    with pytest.raises(ValueError, match="issuer"):
        assume_role_with_federation(IDP, _assertion(iss="https://other.example/saml"),
                                    TRUST, now=NOW)


def test_wrong_audience_rejected():
    with pytest.raises(ValueError, match="audience"):
        assume_role_with_federation(IDP, _assertion(aud="someone-else"), TRUST, now=NOW)


def test_expired_assertion_rejected():
    with pytest.raises(ValueError, match="expired"):
        assume_role_with_federation(IDP, _assertion(exp=int(NOW.timestamp()) - 10),
                                    TRUST, now=NOW)


def test_missing_required_group_rejected():
    with pytest.raises(ValueError, match="required groups"):
        assume_role_with_federation(IDP, _assertion(groups=["other-team"]),
                                    TRUST, now=NOW)


def test_scim_lifecycle():
    directory = SCIMDirectory()
    user = directory.provision("eng-ana", "ana@example.local", ["platform-eng"])
    assert user.active is True
    with pytest.raises(ValueError, match="already provisioned"):
        directory.provision("eng-ana", "ana@example.local", ["platform-eng"])
    directory.update_groups("eng-ana", ["platform-eng", "on-call"])
    assert directory.users["eng-ana"].groups == ["platform-eng", "on-call"]
    directory.deprovision("eng-ana")
    assert directory.active_users() == []
    assert directory.events == [
        "provisioned eng-ana into platform-eng",
        "groups for eng-ana set to platform-eng,on-call",
        "deprovisioned eng-ana",
    ]


def test_scim_unknown_user():
    directory = SCIMDirectory()
    with pytest.raises(ValueError, match="unknown user"):
        directory.deprovision("ghost")
