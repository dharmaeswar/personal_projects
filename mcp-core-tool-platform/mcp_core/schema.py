"""JSON Schema validation (subset) for MCP tool input contracts.

Validates tool call arguments against the JSON Schema a tool declares:
types, required fields, nested properties, enums, numeric bounds, string
length, arrays, and additionalProperties: false. Failures name the field,
so a client can fix the call instead of guessing.
"""

from .jsonrpc import INVALID_PARAMS, JsonRpcError


def validate(instance, schema, path="$"):
    """Return a list of error strings; empty means the instance is valid."""
    errors = []
    if not isinstance(schema, dict):
        return errors
    schema_type = schema.get("type")
    if schema_type:
        errors.extend(_check_type(instance, schema_type, path))
        if errors:
            return errors  # type mismatch makes deeper checks meaningless
    if "enum" in schema and instance not in schema["enum"]:
        errors.append("%s: %r is not one of %s" % (path, instance, schema["enum"]))
    if isinstance(instance, dict):
        for field in schema.get("required", []):
            if field not in instance:
                errors.append("%s: missing required field '%s'" % (path, field))
        props = schema.get("properties", {})
        for key, value in instance.items():
            if key in props:
                errors.extend(validate(value, props[key], "%s.%s" % (path, key)))
            elif schema.get("additionalProperties") is False:
                errors.append("%s: unexpected field '%s'" % (path, key))
    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            errors.append("%s: %s is below minimum %s" % (path, instance, schema["minimum"]))
        if "maximum" in schema and instance > schema["maximum"]:
            errors.append("%s: %s is above maximum %s" % (path, instance, schema["maximum"]))
    if isinstance(instance, str):
        if "minLength" in schema and len(instance) < schema["minLength"]:
            errors.append("%s: shorter than minLength %s" % (path, schema["minLength"]))
        if "maxLength" in schema and len(instance) > schema["maxLength"]:
            errors.append("%s: longer than maxLength %s" % (path, schema["maxLength"]))
    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            errors.append("%s: fewer than minItems %s" % (path, schema["minItems"]))
        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            errors.append("%s: more than maxItems %s" % (path, schema["maxItems"]))
        item_schema = schema.get("items")
        if item_schema:
            for idx, item in enumerate(instance):
                errors.extend(validate(item, item_schema, "%s[%d]" % (path, idx)))
    return errors


def _check_type(instance, schema_type, path):
    checks = {
        "string": isinstance(instance, str),
        "integer": isinstance(instance, int) and not isinstance(instance, bool),
        "number": isinstance(instance, (int, float)) and not isinstance(instance, bool),
        "boolean": isinstance(instance, bool),
        "object": isinstance(instance, dict),
        "array": isinstance(instance, list),
        "null": instance is None,
    }
    if schema_type not in checks:
        return []
    if not checks[schema_type]:
        return ["%s: expected %s, got %s" % (path, schema_type, type(instance).__name__)]
    return []


def validate_or_raise(instance, schema):
    """Validate and raise a JSON-RPC Invalid Params error on failure."""
    errors = validate(instance, schema)
    if errors:
        raise JsonRpcError(INVALID_PARAMS, "Invalid params: " + "; ".join(errors),
                           data={"validationErrors": errors})
