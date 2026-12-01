"""Automated test generation from a JSON API spec.

Given a spec like::

    {"base": "http://127.0.0.1:8765",
     "endpoints": [
       {"name": "list_trades", "method": "GET", "path": "/trades?limit=2",
        "expect_status": 200, "expect_keys": ["items"],
        "contract": {"type": "object", "required": ["items"]}},
       {"name": "missing_trade", "method": "GET", "path": "/trades/999999",
        "expect_status": 404},
     ]}

``generate_tests`` returns pytest source code: one test per endpoint
that hits the live API, checks the expected status, checks the expected
JSON keys, and validates the response against the contract when one is
given (using ``qaops.contracts.validate``). Generated files are written
by the caller; the output is plain, readable test code a human can
review and edit — generation replaces boilerplate, not judgement.
"""
import json


def generate_tests(spec, module_doc="Generated API tests."):
    """Render pytest source for every endpoint in ``spec``."""
    endpoints = spec.get("endpoints", [])
    if not endpoints:
        raise ValueError("spec has no endpoints")
    base = spec.get("base", "BASE")
    lines = [
        f'"""{module_doc}"""',
        "import json",
        "import urllib.request",
        "import urllib.error",
        "",
        "from qaops.contracts import validate",
        "",
        "",
        "def _call(method, path):",
        "    req = urllib.request.Request(BASE + path, method=method)",
        "    try:",
        "        with urllib.request.urlopen(req, timeout=10) as resp:",
        "            return resp.status, json.loads(resp.read() or b\"null\")",
        "    except urllib.error.HTTPError as err:",
        "        return err.code, json.loads(err.read() or b\"null\")",
        "",
        "",
    ]
    if base.startswith("http"):
        lines.insert(4, f'BASE = "{base}"')
    else:
        lines.insert(4, 'BASE = "http://127.0.0.1:8765"')
    for endpoint in endpoints:
        name = endpoint["name"]
        method = endpoint.get("method", "GET")
        path = endpoint["path"]
        status = endpoint.get("expect_status", 200)
        lines.append(f"def test_generated_{name}():")
        lines.append(
            f'    status, payload = _call("{method}", "{path}")')
        lines.append(f"    assert status == {status}, payload")
        for key in endpoint.get("expect_keys", ()):
            lines.append(f'    assert "{key}" in payload')
        contract = endpoint.get("contract")
        if contract:
            rendered = json.dumps(contract, sort_keys=True)
            lines.append(f"    contract = {rendered}")
            lines.append(
                "    assert validate(payload, contract) == [], "
                "validate(payload, contract)")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def spec_from_endpoints(base, endpoints):
    """Build a spec dict from a base URL and endpoint dicts."""
    return {"base": base, "endpoints": list(endpoints)}
