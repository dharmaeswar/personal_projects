import pytest
from integration_surface.partner import PartnerPlatform

def setup():
    p=PartnerPlatform(rate_limit=2)
    a=p.register_app("vercel-like","Deploy","https://partner.example/cb".split(),["atlas:read","clusters:list"])
    return p,a

def test_register_rejects_bad_scope_and_http():
    p=PartnerPlatform()
    with pytest.raises(ValueError): p.register_app("x","n",["https://a/cb"],["admin"])
    with pytest.raises(ValueError): p.register_app("x","n",["http://a/cb"],["atlas:read"])

def test_authorize_scope_ceiling():
    p,a=setup()
    with pytest.raises(ValueError): p.authorize("u1",a,["atlas:write"],now=0)

def test_delegated_call_and_audit():
    p,a=setup(); t=p.authorize("u1",a,["atlas:read"],now=0)
    r=p.call_api(t,"atlas:read",now=1)
    assert r["ok"] and r["user"]=="u1"
    assert p.audit_trail("u1")

def test_insufficient_scope_and_expiry():
    p,a=setup(); t=p.authorize("u1",a,["atlas:read"],ttl=10,now=0)
    assert p.call_api(t,"clusters:list",now=1)["error"]=="insufficient_scope"
    assert p.call_api(t,"atlas:read",now=99)["error"]=="invalid_token"

def test_rate_limit():
    p,a=setup(); t=p.authorize("u1",a,["atlas:read"],now=0)
    assert p.call_api(t,"atlas:read",now=1)["ok"]
    assert p.call_api(t,"atlas:read",now=2)["ok"]
    assert p.call_api(t,"atlas:read",now=3)["error"]=="rate_limited"

def test_revoke_kills_grants():
    p,a=setup(); t=p.authorize("u1",a,["atlas:read"],now=0)
    p.revoke(a)
    assert p.call_api(t,"atlas:read",now=1)["error"]=="invalid_token"
    with pytest.raises(ValueError): p.authorize("u2",a,["atlas:read"],now=1)
