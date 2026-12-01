import pytest

from mcp_core.jsonrpc import INVALID_PARAMS, JsonRpcError
from mcp_core.schema import validate, validate_or_raise
from mcp_core.tools import ToolRegistry, ToolSpec

SCHEMA = {
    "type": "object",
    "properties": {
        "query": {"type": "string", "minLength": 1},
        "limit": {"type": "integer", "minimum": 1, "maximum": 20},
        "tags": {"type": "array", "items": {"type": "string"}, "maxItems": 3},
    },
    "required": ["query"],
    "additionalProperties": False,
}


def test_valid_instance_passes():
    assert validate({"query": "billing", "limit": 5}, SCHEMA) == []


def test_missing_required_field_reported():
    errors = validate({"limit": 5}, SCHEMA)
    assert any("query" in e for e in errors)


def test_wrong_type_reported_by_field():
    errors = validate({"query": 42}, SCHEMA)
    assert errors and "$.query" in errors[0]


def test_number_below_minimum_reported():
    assert any("minimum" in e for e in validate({"query": "x", "limit": 0}, SCHEMA))


def test_unknown_field_rejected():
    errors = validate({"query": "x", "surprise": 1}, SCHEMA)
    assert any("unexpected field" in e for e in errors)


def test_nested_array_item_type_checked():
    errors = validate({"query": "x", "tags": ["a", 2]}, SCHEMA)
    assert any("$.tags[1]" in e for e in errors)


def test_enum_rejected():
    errors = validate("maybe", {"type": "string", "enum": ["yes", "no"]})
    assert errors


def test_validate_or_raise_raises_invalid_params():
    with pytest.raises(JsonRpcError) as exc:
        validate_or_raise({"limit": 5}, SCHEMA)
    assert exc.value.code == INVALID_PARAMS


def _registry():
    registry = ToolRegistry()
    registry.register(ToolSpec("echo", "Echoes back", SCHEMA,
                               lambda args: args["query"], scopes=["tools:use"]))
    return registry


def test_list_tools_returns_contract():
    tools = _registry().list_tools()
    assert tools[0]["name"] == "echo" and tools[0]["inputSchema"] == SCHEMA


def test_call_validates_before_handler_runs():
    registry = _registry()
    with pytest.raises(JsonRpcError) as exc:
        registry.call("echo", {"limit": 5})
    assert exc.value.code == INVALID_PARAMS


def test_call_unknown_tool_is_method_not_found():
    with pytest.raises(JsonRpcError) as exc:
        _registry().call("nope", {})
    assert exc.value.code == -32601


def test_duplicate_registration_rejected():
    registry = _registry()
    with pytest.raises(ValueError):
        registry.register(ToolSpec("echo", "dup", SCHEMA, lambda a: "x"))
