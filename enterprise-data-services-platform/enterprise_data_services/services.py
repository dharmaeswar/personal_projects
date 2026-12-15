"""SOA-style service layer.

Versioned service contracts expose the governed data foundation to analytics
and applications: a caller names a service and a contract version, the
payload is validated against the contract, and every call returns a fixed
envelope — ``{"status": "ok", "data": ...}`` or ``{"status": "error",
"code": ..., "message": ...}``. Unknown services, unsupported versions, and
bad payloads fail with a code, never with an unhandled exception or a
half-filled answer.
"""

# (service, version) -> {field: expected Python type}
CONTRACTS = {
    ("daily_sales_summary", "v1"): {"event_date": str, "store_id": str},
    ("store_profile", "v1"): {"store_id": str},
    ("loyalty_balance", "v1"): {"customer_id": str},
}


class ServiceRegistry:
    def __init__(self):
        self._handlers = {}

    def register(self, name, version, handler):
        self._handlers[(name, version)] = handler

    def call(self, name, version, payload):
        if (name, version) not in CONTRACTS:
            known = sorted({n for (n, _v) in CONTRACTS})
            if name not in known:
                return {
                    "status": "error",
                    "code": "UNKNOWN_SERVICE",
                    "message": f"no service named {name}",
                }
            return {
                "status": "error",
                "code": "UNSUPPORTED_VERSION",
                "message": f"{name} has no contract {version}",
            }
        contract = CONTRACTS[(name, version)]
        for field_name, field_type in contract.items():
            if field_name not in payload:
                return {
                    "status": "error",
                    "code": "MISSING_FIELD",
                    "message": f"payload is missing {field_name}",
                }
            if not isinstance(payload[field_name], field_type):
                return {
                    "status": "error",
                    "code": "BAD_TYPE",
                    "message": f"{field_name} must be a {field_type.__name__}",
                }
        try:
            data = self._handlers[(name, version)](payload)
        except KeyError:
            return {
                "status": "error",
                "code": "NOT_FOUND",
                "message": "no record matches the request",
            }
        except Exception as exc:  # noqa: BLE001 - service boundary: never leak a traceback
            return {"status": "error", "code": "HANDLER_ERROR", "message": str(exc)}
        return {"status": "ok", "data": data}
