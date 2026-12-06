"""Desktop automation flows (Power Automate Desktop shape).

A desktop flow is an ordered list of steps that drive a desktop
application: launch it, type text, click a control, extract a value, or
branch on a condition. Each step retries up to three times, and a run is
idempotent on its run key (same key twice = the first result, no second
execution). Every step is logged for audit.

This is a local model of that shape in standard-library Python. It does
not drive a real desktop, does not call Power Automate Desktop, and no
real application is launched: the "applications" are deterministic
stand-ins that record what *would* have been typed or clicked, so every
behaviour is testable offline. A real deployment swaps the stand-in for a
driver that speaks the desktop automation API behind the same step
interface.
"""

from __future__ import annotations

MAX_RETRIES = 3

# Stand-in desktop applications and the controls they expose. Values are
# fixed so runs are reproducible; an extract step reads the value a real
# flow would read off the screen.
APPLICATIONS = {
    "billing-portal": {
        "controls": ["account_id", "invoice_total", "submit"],
        "values": {"account_id": "AC-1042", "invoice_total": "1840.50"},
    },
    "crm": {
        "controls": ["customer_name", "case_status", "save"],
        "values": {"customer_name": "Acme Telecom", "case_status": "Open"},
    },
    "legacy-erp": {
        "controls": ["order_number", "ship_date", "confirm"],
        "values": {"order_number": "ORD-7781", "ship_date": "2026-12-04"},
    },
}


class FlowError(Exception):
    """A desktop flow step failed after all retries."""


class DesktopFlow:
    """One desktop automation flow: named steps over a stand-in app."""

    def __init__(self, name, app, steps):
        self.name = name
        self.app = app
        self.steps = steps  # list of dicts: {"kind": ..., ...}
        self.run_log = []  # append-only step results
        self._run_keys = {}  # run key -> result (idempotency)

    def run(self, run_key, inputs=None):
        """Run the flow once. Re-running the same key returns the first result."""
        if run_key in self._run_keys:
            return self._run_keys[run_key]
        inputs = inputs or {}
        extracted = {}
        failed = None
        for step in self.steps:
            ok, detail = self._run_step(step, inputs, extracted)
            self.run_log.append(
                {"step": step.get("name", step["kind"]), "ok": ok, "detail": detail}
            )
            if not ok:
                failed = detail
                break
        result = {
            "flow": self.name,
            "run_key": run_key,
            "status": "FAILED" if failed else "COMPLETED",
            "failed_step": failed,
            "extracted": extracted,
            "steps_run": len(self.run_log),
        }
        self._run_keys[run_key] = result
        return result

    def _run_step(self, step, inputs, extracted):
        app = APPLICATIONS.get(self.app)
        if app is None:
            return False, f"unknown application {self.app!r}"
        kind = step["kind"]
        last_detail = ""
        for attempt in range(1, MAX_RETRIES + 1):
            ok, detail = self._try_step(kind, step, app, inputs, extracted, attempt)
            last_detail = detail
            if ok:
                return True, detail
        return False, f"{kind} step {step.get('name', '')!r} failed after {MAX_RETRIES} tries: {last_detail}"

    def _try_step(self, kind, step, app, inputs, extracted, attempt):
        if kind == "launch":
            return True, f"launched {self.app}"
        if kind == "type":
            control = step["control"]
            if control not in app["controls"]:
                return False, f"control {control!r} not found in {self.app}"
            value = inputs.get(step.get("input_key", control), step.get("value", ""))
            return True, f"typed {value!r} into {control}"
        if kind == "click":
            control = step["control"]
            if control not in app["controls"]:
                return False, f"control {control!r} not found in {self.app}"
            return True, f"clicked {control}"
        if kind == "extract":
            control = step["control"]
            if control not in app["values"]:
                return False, f"no readable value for {control!r}"
            extracted[step.get("as", control)] = app["values"][control]
            return True, f"extracted {control}={app['values'][control]}"
        if kind == "condition":
            # Branch on an extracted value; a false branch is a clean skip,
            # not a failure, and the step records which branch was taken.
            field = step["field"]
            expected = step["equals"]
            taken = "then" if extracted.get(field) == expected else "else"
            return True, f"condition {field}=={expected}: took {taken} branch"
        if kind == "flaky":
            # Deterministic flake: fails until the configured attempt, so
            # retry behaviour is testable without real timing.
            succeed_on = step.get("succeed_on_attempt", 2)
            if attempt < succeed_on:
                return False, f"transient failure on attempt {attempt}"
            return True, f"succeeded on attempt {attempt}"
        return False, f"unknown step kind {kind!r}"


# The seeded demo flow: pull an invoice total out of the billing portal
# and submit it when it matches the expected amount.
INVOICE_FLOW_STEPS = [
    {"kind": "launch", "name": "launch billing portal"},
    {"kind": "type", "name": "enter account", "control": "account_id", "input_key": "account_id"},
    {"kind": "extract", "name": "read invoice total", "control": "invoice_total", "as": "total"},
    {"kind": "condition", "name": "check total", "field": "total", "equals": "1840.50"},
    {"kind": "click", "name": "submit invoice", "control": "submit"},
]


def build_invoice_flow():
    return DesktopFlow("invoice-submission", "billing-portal", INVOICE_FLOW_STEPS)
