"""Input-schema validation for prepayment scoring requests.

Every field is checked before any model runs, so a bad request fails with
a 422 and a per-field error list instead of a stack trace or a silent
default. Ranges mirror ordinary agency mortgage underwriting bounds.
"""

FIELD_SPECS = {
    "loan_id": {"type": str, "required": True},
    "wac": {"type": (int, float), "required": True, "min": 0.0, "max": 20.0},
    "current_rate": {"type": (int, float), "required": True, "min": 0.0, "max": 20.0},
    "loan_age_months": {"type": int, "required": True, "min": 0, "max": 360},
    "remaining_term_months": {"type": int, "required": True, "min": 1, "max": 360},
    "ltv": {"type": (int, float), "required": True, "min": 0.0, "max": 1.0},
    "fico": {"type": int, "required": True, "min": 300, "max": 850},
    "balance": {"type": (int, float), "required": True, "min": 0.0, "max": 10_000_000.0},
}


class ValidationError(ValueError):
    """Raised with a per-field error dict when a request is invalid."""

    def __init__(self, errors):
        super().__init__("invalid scoring request")
        self.errors = errors


def validate_request(payload):
    """Validate a scoring request dict; return a cleaned copy or raise."""
    if not isinstance(payload, dict):
        raise ValidationError({"request": "request body must be a JSON object"})
    errors = {}
    cleaned = {}
    for field, spec in FIELD_SPECS.items():
        value = payload.get(field)
        if value is None:
            if spec["required"]:
                errors[field] = "missing required field"
            continue
        if isinstance(value, bool) or not isinstance(value, spec["type"]):
            errors[field] = "wrong type: expected %s" % (
                spec["type"].__name__ if isinstance(spec["type"], type) else "number")
            continue
        if "min" in spec and value < spec["min"]:
            errors[field] = "below minimum %s" % spec["min"]
        elif "max" in spec and value > spec["max"]:
            errors[field] = "above maximum %s" % spec["max"]
        else:
            cleaned[field] = value
    unknown = sorted(set(payload) - set(FIELD_SPECS) - {"model_version"})
    for field in unknown:
        errors[field] = "unknown field"
    if errors:
        raise ValidationError(errors)
    return cleaned
