import pytest

from mcp_core.authz import AuthorizationError, Authorizer
from mcp_core.tools import ToolSpec

SCHEMA = {"type": "object", "properties": {}, "additionalProperties": False}


def _tool(scopes):
    return ToolSpec("issue_create", "Open an issue", SCHEMA,
                    lambda a: "ok", scopes=scopes)


def test_allow_when_all_scopes_held():
    authz = Authorizer()
    authz.authorize({"id": "alice", "scopes": ["issues:write", "repos:read"]},
                    _tool(["issues:write"]))
    assert authz.audit_log[0]["allowed"] is True


def test_deny_when_scope_missing():
    authz = Authorizer()
    with pytest.raises(AuthorizationError) as exc:
        authz.authorize({"id": "bob", "scopes": ["repos:read"]},
                        _tool(["issues:write"]))
    assert "issues:write" in str(exc.value)
    assert authz.audit_log[0]["allowed"] is False
    assert authz.denials()[0]["caller"] == "bob"


def test_deny_by_default_for_scope_free_tool_call():
    # A tool with no scopes needs no authorization; a scoped tool with an
    # empty caller scope set is denied.
    authz = Authorizer()
    with pytest.raises(AuthorizationError):
        authz.authorize({"id": "anon", "scopes": []}, _tool(["repos:read"]))


def test_audit_log_records_reason():
    authz = Authorizer()
    try:
        authz.authorize({"id": "carol", "scopes": []}, _tool(["a", "b"]))
    except AuthorizationError:
        pass
    entry = authz.audit_log[0]
    assert "missing scopes" in entry["reason"] and "a" in entry["reason"]


def test_tool_without_scopes_is_open():
    authz = Authorizer()
    authz.authorize({"id": "dave", "scopes": []}, _tool([]))
    assert authz.audit_log[0]["allowed"] is True
