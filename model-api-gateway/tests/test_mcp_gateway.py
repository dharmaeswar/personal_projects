"""Tests for the MCP Tool Gateway (gateway/mcp_gateway.py)."""

import pytest

from gateway.mcp_gateway import (
    AuthorizationError,
    ToolDefinition,
    ToolGateway,
    ToolRegistry,
    ValidationError,
    validate_against_schema,
)


def _cost_tool(version="1.0"):
    return ToolDefinition(
        name="estimate_cost",
        description="Estimate token cost.",
        input_schema={"type": "object", "required": ["model", "prompt_tokens"],
                      "properties": {
                          "model": {"type": "string"},
                          "prompt_tokens": {"type": "integer", "minimum": 1},
                      }},
        output_schema={"type": "object", "required": ["cost_usd"],
                       "properties": {"cost_usd": {"type": "number"}}},
        handler=lambda args: {"cost_usd": args["prompt_tokens"] * 0.00001},
        version=version,
        scopes=["cost:read"],
    )


def test_schema_validation_accepts_valid_args():
    assert validate_against_schema(
        {"model": "gemini", "prompt_tokens": 10},
        {"type": "object", "required": ["model", "prompt_tokens"],
         "properties": {"model": {"type": "string"},
                        "prompt_tokens": {"type": "integer", "minimum": 1}}})


def test_schema_validation_rejects_missing_required():
    with pytest.raises(ValidationError, match="missing required"):
        validate_against_schema({"model": "gemini"}, {"type": "object",
                                "required": ["prompt_tokens"]})


def test_schema_validation_rejects_wrong_type_and_bounds():
    with pytest.raises(ValidationError):
        validate_against_schema({"n": "x"}, {"type": "object",
                                "properties": {"n": {"type": "integer"}}})
    with pytest.raises(ValidationError):
        validate_against_schema({"n": 0}, {"type": "object",
                                "properties": {"n": {"type": "integer",
                                                     "minimum": 1}}})


def test_registry_versioning_keeps_old_version_callable():
    registry = ToolRegistry()
    registry.register(_cost_tool("1.0"))
    registry.register(_cost_tool("2.0"))
    assert registry.get("estimate_cost").version == "2.0"
    assert registry.get("estimate_cost", version="1.0").version == "1.0"


def test_gateway_call_happy_path_returns_result_and_trace():
    gateway = ToolGateway()
    gateway.register(_cost_tool())
    result = gateway.call("estimate_cost",
                          {"model": "gemini", "prompt_tokens": 1000},
                          scopes=["cost:read"])
    assert result.result == {"cost_usd": 0.01}
    assert result.tool_version == "1.0"
    steps = [s["step"] for s in result.trace.to_dict()["steps"]]
    assert steps == ["authorize", "validate_arguments", "translate",
                     "execute", "validate_output"]
    assert gateway.audit_log[-1]["outcome"] == "ok"


def test_gateway_call_rejects_missing_scope_and_audits_denial():
    gateway = ToolGateway()
    gateway.register(_cost_tool())
    with pytest.raises(AuthorizationError):
        gateway.call("estimate_cost",
                     {"model": "gemini", "prompt_tokens": 1000},
                     scopes=[])
    assert "error" in gateway.audit_log[-1]["outcome"]


def test_gateway_call_rejects_bad_arguments():
    gateway = ToolGateway()
    gateway.register(_cost_tool())
    with pytest.raises(ValidationError):
        gateway.call("estimate_cost", {"model": "gemini"},
                     scopes=["cost:read"])


def test_gateway_call_rejects_unknown_tool():
    gateway = ToolGateway()
    with pytest.raises(Exception, match="unknown tool"):
        gateway.call("nope", {}, scopes=[])


def test_gateway_call_rejects_bad_output_schema():
    bad = ToolDefinition(
        name="broken", description="Returns the wrong shape.",
        input_schema={"type": "object", "properties": {}},
        output_schema={"type": "object", "required": ["value"],
                       "properties": {"value": {"type": "number"}}},
        handler=lambda args: {"other": 1},
        scopes=[])
    gateway = ToolGateway()
    gateway.register(bad)
    with pytest.raises(ValidationError):
        gateway.call("broken", {}, scopes=[])


def test_list_tools_returns_agent_cards():
    gateway = ToolGateway()
    gateway.register(_cost_tool())
    cards = gateway.registry.list_tools()
    assert len(cards) == 1
    assert cards[0]["name"] == "estimate_cost"
    assert cards[0]["scopes"] == ["cost:read"]
