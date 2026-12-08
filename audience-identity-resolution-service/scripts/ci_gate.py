"""CI gate for the Audience Identity Resolution Service.

The one command a CI/CD pipeline step runs before a deploy: run the unit
tests, boot the real API on an ephemeral port, and prove the service
answers health, ingest, lookup, and metrics requests end to end. Every
gate prints one PASS/FAIL line; the process exits 0 only when all gates
pass, so a pipeline can fail the build on any red gate.

Run:  python scripts/ci_gate.py
Standard library only (pytest is invoked as a subprocess, same as CI).
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable, List, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from identity_service.api import serve  # noqa: E402

SMOKE_EVENTS = [
    {"ts": "2026-12-08T10:00:00Z",
     "identifiers": {"device_id": "tv-900", "email_hash": "e-900"},
     "channel": "ctv", "event_type": "impression"},
    {"ts": "2026-12-08T10:05:00Z",
     "identifiers": {"maid": "m-900", "email_hash": "e-900"},
     "channel": "mobile", "event_type": "click"},
]


@dataclass
class GateResult:
    name: str
    passed: bool
    detail: str


def parse_pytest_summary(output: str) -> Optional[int]:
    """Passed-test count from pytest's last summary line, or None.

    pytest prints e.g. ``52 passed in 1.23s`` or
    ``1 failed, 51 passed in 2.00s``. Any failure means the gate fails,
    so only a clean ``N passed`` line counts.
    """
    for line in reversed(output.strip().splitlines()):
        line = line.strip()
        if "failed" in line or "error" in line:
            return None
        match = re.match(r"^(\d+) passed", line)
        if match:
            return int(match.group(1))
    return None


def gate_unit_tests() -> GateResult:
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )
    passed = parse_pytest_summary(proc.stdout + proc.stderr)
    if proc.returncode == 0 and passed is not None:
        return GateResult("unit tests", True, f"{passed} passed")
    tail = (proc.stdout + proc.stderr).strip().splitlines()[-1:]
    return GateResult(
        "unit tests", False,
        f"pytest exit {proc.returncode}: {tail[0] if tail else 'no output'}",
    )


def http_json(method: str, url: str, payload: Optional[dict] = None) -> tuple:
    """One HTTP call; returns (status, parsed JSON body or {})."""
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read().decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return exc.code, {}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return 0, {"error": str(exc)}


def check_endpoint(base: str, method: str, path: str, payload: Optional[dict],
                   want_status: int, check: Callable[[dict], bool]) -> tuple:
    """Probe one endpoint; returns (passed, detail string)."""
    status, body = http_json(method, base + path, payload)
    if status != want_status:
        return False, f"{method} {path} -> HTTP {status} (want {want_status})"
    if not check(body):
        return False, f"{method} {path} -> unexpected body {body!r}"
    return True, f"{method} {path} -> HTTP {status}"


def gate_api_smoke() -> GateResult:
    server = serve("127.0.0.1", 0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    try:
        checks = [
            check_endpoint(base, "GET", "/health", None, 200,
                           lambda b: b.get("status") == "ok"),
            check_endpoint(base, "POST", "/events", {"events": SMOKE_EVENTS}, 200,
                           lambda b: b.get("accepted") == 2),
            check_endpoint(base, "GET", "/identities/maid/m-900", None, 200,
                           lambda b: b.get("cluster_id") is not None
                           and "tv-900" in str(b.get("identifiers", []))),
            check_endpoint(base, "GET", "/metrics", None, 200,
                           lambda b: isinstance(b.get("counters"), dict)),
        ]
        failed = [detail for ok, detail in checks if not ok]
        if failed:
            return GateResult("api smoke", False, "; ".join(failed))
        return GateResult("api smoke", True,
                          "health ok, 2 events ingested, lookup resolved, metrics live")
    finally:
        server.shutdown()
        server.server_close()


def gate_demo() -> GateResult:
    proc = subprocess.run(
        [sys.executable, "run_demo.py"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=120,
    )
    if proc.returncode == 0:
        return GateResult("demo", True, "run_demo.py exits 0")
    return GateResult("demo", False, f"run_demo.py exit {proc.returncode}")


def summarize(results: List[GateResult]) -> int:
    """Print the gate report; return the process exit code (0 = all pass)."""
    for result in results:
        print(f"GATE {result.name}: {'PASS' if result.passed else 'FAIL'} — {result.detail}")
    failed = [r.name for r in results if not r.passed]
    if failed:
        print(f"CI GATE: FAIL ({len(failed)} failing: {', '.join(failed)})")
        return 1
    print(f"CI GATE: PASS ({len(results)}/{len(results)} gates)")
    return 0


def main() -> int:
    return summarize([gate_unit_tests(), gate_api_smoke(), gate_demo()])


if __name__ == "__main__":
    raise SystemExit(main())
