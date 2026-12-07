"""Tests for the Cortex Tools layer (mcp_core/cortex.py).

Deterministic: handlers are seeded fakes, the clock is a counter, and no
real sleep ever happens — backoff is recorded, not waited on.
"""

import itertools

import pytest

from mcp_core.cortex import (
    ERROR_AUTHZ,
    ERROR_INTERNAL,
    ERROR_NOT_FOUND,
    ERROR_RATE_LIMITED,
    ERROR_TRANSIENT,
    ERROR_VALIDATION,
    CortexRegistry,
    CortexTool,
    ToolError,
)

SCHEMA = {
    "type": "object",
    "properties": {"query": {"type": "string"}},
    "required": ["query"],
    "additionalProperties": False,
}


def make_tool(name="search", environments=("dev", "staging", "prod"),
              jurisdictions=("US", "EU"), scopes=(), handler=None):
    def _handler(arguments, attempt=1):
        return "ok:%s" % arguments["query"]

    return CortexTool(name, "Search seeded records", SCHEMA,
                      handler or _handler, scopes=scopes,
                      environments=environments,
                      jurisdictions=jurisdictions)


def make_registry():
    clock = itertools.count(start=1000)
    return CortexRegistry(clock=lambda: next(clock) / 1000.0)


def test_discover_hides_prod_only_tool_in_dev():
    reg = make_registry()
    reg.register(make_tool("dev_tool", environments=("dev",)))
    reg.register(make_tool("prod_tool", environments=("prod",)))
    assert [t["name"] for t in reg.discover("dev", "US")] == ["dev_tool"]
    assert [t["name"] for t in reg.discover("prod", "US")] == ["prod_tool"]


def test_discover_hides_us_only_tool_in_eu():
    reg = make_registry()
    reg.register(make_tool("us_tool", jurisdictions=("US",)))
    reg.register(make_tool("eu_tool", jurisdictions=("EU",)))
    assert [t["name"] for t in reg.discover("prod", "EU")] == ["eu_tool"]
    assert [t["name"] for t in reg.discover("prod", "US")] == ["us_tool"]


def test_discover_unknown_environment_returns_nothing():
    reg = make_registry()
    reg.register(make_tool())
    assert reg.discover("qa", "US") == []
    assert reg.discover("prod", "APAC") == []


def test_discover_scope_filter():
    reg = make_registry()
    reg.register(make_tool("open_tool"))
    reg.register(make_tool("scoped_tool", scopes=("tools:write",)))
    assert [t["name"] for t in reg.discover("prod", "US")] == [
        "open_tool", "scoped_tool"]
    # A tool with no required scopes is visible to every caller; the scoped
    # tool appears only for callers holding its scope.
    assert [t["name"] for t in reg.discover(
        "prod", "US", scopes=("tools:write",))] == ["open_tool", "scoped_tool"]
    assert [t["name"] for t in reg.discover(
        "prod", "US", scopes=("tools:read",))] == ["open_tool"]


def test_discover_lists_deprecated_tool_with_version_and_scopes():
    reg = make_registry()
    tool = make_tool()
    tool.deprecated = True
    tool.version = "2.0"
    reg.register(tool)
    found = reg.discover("prod", "US")
    assert found[0]["deprecated"] is True
    assert found[0]["version"] == "2.0"
    assert found[0]["environments"] == ["dev", "staging", "prod"]
    assert found[0]["jurisdictions"] == ["US", "EU"]


def test_duplicate_registration_raises():
    reg = make_registry()
    reg.register(make_tool())
    with pytest.raises(ValueError):
        reg.register(make_tool())


def test_execute_success_first_attempt():
    reg = make_registry()
    reg.register(make_tool())
    result = reg.execute("search", {"query": "snowflake"})
    assert result["content"][0]["text"] == "ok:snowflake"
    assert result["attempts"] == 1
    assert result["backoffs_seconds"] == []
    assert result["isError"] is False


def test_execute_retries_transient_then_succeeds():
    attempts_seen = []

    def flaky(arguments, attempt=1):
        attempts_seen.append(attempt)
        if attempt < 3:
            raise ToolError("downstream timeout", ERROR_TRANSIENT)
        return "recovered"

    reg = make_registry()
    reg.register(make_tool(handler=flaky))
    result = reg.execute("search", {"query": "x"})
    assert result["content"][0]["text"] == "recovered"
    assert result["attempts"] == 3
    assert result["backoffs_seconds"] == [1.0, 2.0]
    assert attempts_seen == [1, 2, 3]


def test_execute_rate_limited_is_retryable():
    def limited(arguments, attempt=1):
        if attempt == 1:
            raise ToolError("slow down", ERROR_RATE_LIMITED)
        return "second try"

    reg = make_registry()
    reg.register(make_tool(handler=limited))
    result = reg.execute("search", {"query": "x"})
    assert result["attempts"] == 2
    assert result["backoffs_seconds"] == [1.0]


def test_execute_validation_failure_fails_fast():
    calls = []

    def handler(arguments, attempt=1):
        calls.append(attempt)
        return "never"

    reg = make_registry()
    reg.register(make_tool(handler=handler))
    with pytest.raises(ToolError) as excinfo:
        reg.execute("search", {"query": 42})
    assert excinfo.value.code == ERROR_VALIDATION
    assert excinfo.value.retryable is False
    assert calls == []


def test_execute_unknown_tool_is_not_found():
    reg = make_registry()
    with pytest.raises(ToolError) as excinfo:
        reg.execute("missing", {"query": "x"})
    assert excinfo.value.code == ERROR_NOT_FOUND


def test_execute_tool_hidden_in_environment_is_not_found():
    reg = make_registry()
    reg.register(make_tool("prod_tool", environments=("prod",)))
    with pytest.raises(ToolError) as excinfo:
        reg.execute("prod_tool", {"query": "x"}, environment="dev")
    assert excinfo.value.code == ERROR_NOT_FOUND


def test_execute_authorize_denial_fails_fast():
    def deny(caller, tool, arguments):
        raise ToolError("caller lacks scope", ERROR_AUTHZ)

    reg = make_registry()
    reg.register(make_tool())
    with pytest.raises(ToolError) as excinfo:
        reg.execute("search", {"query": "x"}, authorize=deny)
    assert excinfo.value.code == ERROR_AUTHZ
    assert excinfo.value.retryable is False


def test_execute_authorize_allow_passes():
    seen = []

    def allow(caller, tool, arguments):
        seen.append((caller, tool.name))

    reg = make_registry()
    reg.register(make_tool())
    result = reg.execute("search", {"query": "x"},
                         caller={"id": "agent-1"}, authorize=allow)
    assert result["attempts"] == 1
    assert seen == [({"id": "agent-1"}, "search")]


def test_execute_exhausts_retries_on_persistent_transient():
    def always_down(arguments, attempt=1):
        raise ToolError("still down", ERROR_TRANSIENT)

    reg = make_registry()
    reg.register(make_tool(handler=always_down))
    with pytest.raises(ToolError) as excinfo:
        reg.execute("search", {"query": "x"})
    assert excinfo.value.code == ERROR_TRANSIENT
    assert excinfo.value.retryable is True
    assert reg.metrics.calls["search"] == 1
    assert reg.metrics.errors["search"][ERROR_TRANSIENT] == 1
    assert reg.metrics.error_rate("search") == 1.0


def test_execute_handler_bug_is_internal_and_not_retried():
    calls = []

    def buggy(arguments, attempt=1):
        calls.append(attempt)
        raise RuntimeError("boom")

    reg = make_registry()
    reg.register(make_tool(handler=buggy))
    with pytest.raises(ToolError) as excinfo:
        reg.execute("search", {"query": "x"})
    assert excinfo.value.code == ERROR_INTERNAL
    assert excinfo.value.retryable is False
    assert calls == [1]


def test_idempotency_key_replays_without_rerunning():
    calls = []

    def handler(arguments, attempt=1):
        calls.append(attempt)
        return "ran once"

    reg = make_registry()
    reg.register(make_tool(handler=handler))
    first = reg.execute("search", {"query": "x"}, idempotency_key="key-1")
    second = reg.execute("search", {"query": "y"}, idempotency_key="key-1")
    assert calls == [1]
    assert second["content"][0]["text"] == "ran once"
    assert second["idempotent_replay"] is True
    assert first.get("idempotent_replay") is None


def test_metrics_health_snapshot():
    def buggy(arguments, attempt=1):
        raise RuntimeError("boom")

    reg = make_registry()
    reg.register(make_tool())
    reg.execute("search", {"query": "a"})
    reg.execute("search", {"query": "b"})
    reg.register(make_tool(name="broken", handler=buggy))
    with pytest.raises(ToolError):
        reg.execute("broken", {"query": "b"})
    health = reg.metrics.health()
    assert health["search"]["calls"] == 2
    assert health["search"]["errors"] == {}
    assert health["search"]["error_rate"] == 0.0
    assert health["broken"]["calls"] == 1
    assert health["broken"]["errors"] == {ERROR_INTERNAL: 1}
    assert health["broken"]["error_rate"] == 1.0
    assert health["search"]["max_latency_ms"] >= 0


def test_backoff_is_exponential():
    reg = make_registry()
    assert reg.backoff_for(1) == 1.0
    assert reg.backoff_for(2) == 2.0
    assert reg.backoff_for(3) == 4.0
    assert reg.backoff_for(4) == 8.0


def test_tool_error_to_dict():
    err = ToolError("too many requests", ERROR_RATE_LIMITED)
    assert err.to_dict() == {"code": ERROR_RATE_LIMITED,
                             "message": "too many requests",
                             "retryable": True}
    assert ToolError("bad input", ERROR_VALIDATION).retryable is False
    assert ToolError("custom", ERROR_INTERNAL, retryable=True).retryable is True
