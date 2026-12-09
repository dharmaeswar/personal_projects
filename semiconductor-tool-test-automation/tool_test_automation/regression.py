"""Seeded regression suite for a semiconductor chamber model.

A deterministic model of one process chamber — temperature,
pressure, valve state and a safety interlock — driven by scripted
recipe steps. Each step carries expectations; the runner checks
them and reports pass/fail per step and per scenario, the shape a
test-automation run for tool software produces.
"""

AMBIENT_TEMP = 25.0
MAX_SAFE_TEMP = 300.0
MIN_PRESSURE = 0.5


class Chamber:
    """One chamber: temp (C), pressure (Torr), valve, interlock."""

    def __init__(self):
        self.temp = AMBIENT_TEMP
        self.pressure = 101.3
        self.valve_open = False
        self.interlock = False
        self.time = 0.0

    def heat_to(self, target, rate=5.0):
        step = rate if target >= self.temp else -rate
        while abs(self.temp - target) > 0.5:
            self.temp += step
            self.time += 1.0
            if self.temp > MAX_SAFE_TEMP:
                self.interlock = True
            if (step > 0 and self.temp >= target) or \
                    (step < 0 and self.temp <= target):
                break
        self.temp = round(min(self.temp, target) if step > 0
                          else max(self.temp, target), 1)
        if self.temp > MAX_SAFE_TEMP:
            self.interlock = True

    def pump_to(self, target, rate=10.0):
        step = -rate if target < self.pressure else rate
        while abs(self.pressure - target) > 0.5:
            self.pressure += step
            self.time += 1.0
            if (step < 0 and self.pressure <= target) or \
                    (step > 0 and self.pressure >= target):
                break
        self.pressure = round(max(self.pressure, target) if step < 0
                              else min(self.pressure, target), 1)

    def wait(self, seconds):
        self.time += float(seconds)
        # Chamber drifts back toward ambient while idle.
        self.temp = round(self.temp + (AMBIENT_TEMP - self.temp)
                          * 0.001 * seconds, 1)

    def open_valve(self):
        self.valve_open = True
        if self.pressure < MIN_PRESSURE:
            self.interlock = True

    def close_valve(self):
        self.valve_open = False

    def state(self):
        return {
            "temp": self.temp,
            "pressure": self.pressure,
            "valve_open": self.valve_open,
            "interlock": self.interlock,
            "time": self.time,
        }


def _check_expectation(state, expect):
    """Return a list of failure messages for unmet expectations."""
    failures = []
    if "temp" in expect:
        low, high = expect["temp"]
        if not low <= state["temp"] <= high:
            failures.append(
                "temp %.1f outside [%s, %s]"
                % (state["temp"], low, high))
    if "pressure" in expect:
        low, high = expect["pressure"]
        if not low <= state["pressure"] <= high:
            failures.append(
                "pressure %.1f outside [%s, %s]"
                % (state["pressure"], low, high))
    if "valve_open" in expect and \
            state["valve_open"] != expect["valve_open"]:
        failures.append("valve_open is %s, expected %s"
                        % (state["valve_open"], expect["valve_open"]))
    if "interlock" in expect and \
            state["interlock"] != expect["interlock"]:
        failures.append("interlock is %s, expected %s"
                        % (state["interlock"], expect["interlock"]))
    return failures


def run_scenario(scenario):
    """Run one scenario dict. Returns a result dict."""
    chamber = Chamber()
    step_results = []
    for step in scenario.get("steps", []):
        action = step["action"]
        if action == "heat_to":
            chamber.heat_to(step["target"])
        elif action == "pump_to":
            chamber.pump_to(step["target"])
        elif action == "wait":
            chamber.wait(step["seconds"])
        elif action == "open_valve":
            chamber.open_valve()
        elif action == "close_valve":
            chamber.close_valve()
        else:
            raise ValueError("unknown action: %s" % action)
        failures = _check_expectation(
            chamber.state(), step.get("expect", {}))
        step_results.append({
            "name": step.get("name", action),
            "action": action,
            "passed": not failures,
            "failures": failures,
            "state": chamber.state(),
        })
    passed = all(s["passed"] for s in step_results)
    return {
        "name": scenario.get("name", "unnamed"),
        "passed": passed,
        "steps": step_results,
    }


def run_suite(suite):
    """Run a suite dict {"scenarios": [...]}. Returns result dict."""
    scenarios = [run_scenario(s) for s in suite.get("scenarios", [])]
    return {
        "scenarios": scenarios,
        "total": len(scenarios),
        "passed": sum(1 for s in scenarios if s["passed"]),
        "failed": sum(1 for s in scenarios if not s["passed"]),
        "steps_total": sum(len(s["steps"]) for s in scenarios),
        "steps_passed": sum(
            1 for s in scenarios for st in s["steps"] if st["passed"]),
    }
