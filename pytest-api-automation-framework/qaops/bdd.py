"""BDD-style scenario runner with grouped suites and JUnit reporting.

A small, stdlib-only quality-engineering layer in the shape of the tools a
QA team runs in CI (Cucumber-style feature files, TestNG-style groups, and
the JUnit XML report Jenkins publishes). It is NOT Cucumber, TestNG,
Selenium, or Playwright: it parses Gherkin-like text, maps each step to a
Python callable by regex, filters scenarios by tag/group, retries flaky
scenarios, and renders results as JUnit XML plus a plain summary dict a
pipeline step can gate on. Browser steps plug in as ordinary callables, so
a real WebDriver/Playwright step definition can replace a stub without
changing feature files or reporting.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from xml.etree.ElementTree import Element, SubElement, tostring

_STEP_RE = re.compile(r"^(Given|When|Then|And|But)\s+(.*)$")
_TAG_RE = re.compile(r"^@[\w-]+(\s+@[\w-]+)*$")


@dataclass
class Step:
    keyword: str  # normalized: Given / When / Then (And/But inherit)
    text: str


@dataclass
class Scenario:
    name: str
    tags: tuple = ()
    steps: list = field(default_factory=list)


@dataclass
class Feature:
    name: str
    scenarios: list = field(default_factory=list)


@dataclass
class ScenarioResult:
    feature: str
    scenario: str
    tags: tuple
    status: str  # passed / failed / undefined / skipped
    attempts: int = 1
    duration_s: float = 0.0
    error: str = ""


def parse_feature(text: str) -> Feature:
    """Parse Gherkin-like text. Raises ValueError on malformed input."""
    feature = None
    pending_tags: list = []
    current: Scenario | None = None
    last_keyword = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if _TAG_RE.match(line):
            pending_tags = [t[1:] for t in line.split()]
            continue
        if line.startswith("Feature:"):
            if feature is not None:
                raise ValueError("only one Feature per file")
            feature = Feature(name=line[len("Feature:"):].strip())
            if not feature.name:
                raise ValueError("Feature needs a name")
            continue
        if line.startswith("Scenario:"):
            if feature is None:
                raise ValueError("Scenario before Feature")
            current = Scenario(name=line[len("Scenario:"):].strip(),
                               tags=tuple(pending_tags))
            if not current.name:
                raise ValueError("Scenario needs a name")
            pending_tags = []
            last_keyword = None
            feature.scenarios.append(current)
            continue
        m = _STEP_RE.match(line)
        if m:
            if current is None:
                raise ValueError(f"step outside a scenario: {line!r}")
            keyword, step_text = m.group(1), m.group(2).strip()
            if keyword in ("And", "But"):
                if last_keyword is None:
                    raise ValueError(f"{keyword} with no previous step")
                keyword = last_keyword
            else:
                last_keyword = keyword
            current.steps.append(Step(keyword=keyword, text=step_text))
            continue
        raise ValueError(f"unrecognized line: {line!r}")
    if feature is None:
        raise ValueError("no Feature found")
    if not feature.scenarios:
        raise ValueError("feature has no scenarios")
    for sc in feature.scenarios:
        if not sc.steps:
            raise ValueError(f"scenario {sc.name!r} has no steps")
    return feature


def _match(step_text: str, step_defs: dict):
    for pattern, fn in step_defs.items():
        m = re.fullmatch(pattern, step_text)
        if m:
            return fn, m.groups()
    return None, ()


def run_scenarios(feature: Feature, step_defs: dict, include_tags=None,
                  exclude_tags=None, retries: int = 0) -> list:
    """Run scenarios; tag filters act like TestNG groups.

    Each attempt gets a fresh context dict. A scenario with an unmatched
    step is 'undefined' (never silently passed). Failures retry up to
    `retries` extra attempts; a pass after a failure still reports the
    attempt count so flakiness stays visible.
    """
    include = set(include_tags or ())
    exclude = set(exclude_tags or ())
    results = []
    for sc in feature.scenarios:
        tags = set(sc.tags)
        if (include and not tags & include) or tags & exclude:
            results.append(ScenarioResult(feature.name, sc.name, sc.tags,
                                          "skipped", attempts=0))
            continue
        start = time.perf_counter()
        status, error, attempts = "failed", "", 0
        for attempt in range(1, retries + 2):
            attempts = attempt
            context: dict = {}
            try:
                for step in sc.steps:
                    fn, groups = _match(step.text, step_defs)
                    if fn is None:
                        status = "undefined"
                        error = f"no step definition for: {step.text!r}"
                        break
                    fn(context, *groups)
                else:
                    status, error = "passed", ""
            except Exception as exc:  # step assertion / driver error
                status, error = "failed", f"{type(exc).__name__}: {exc}"
            if status == "passed":
                break
            if status == "undefined":
                break  # retrying cannot define a missing step
        results.append(ScenarioResult(
            feature.name, sc.name, sc.tags, status, attempts=attempts,
            duration_s=round(time.perf_counter() - start, 6), error=error))
    return results


def summarize(results: list) -> dict:
    counts = {"passed": 0, "failed": 0, "undefined": 0, "skipped": 0}
    flaky = []
    for r in results:
        counts[r.status] = counts.get(r.status, 0) + 1
        if r.status == "passed" and r.attempts > 1:
            flaky.append(r.scenario)
    return {"total": len(results), **counts, "flaky": flaky,
            "gate_pass": counts["failed"] == 0 and counts["undefined"] == 0}


def junit_xml(results: list, suite_name: str = "bdd-suite") -> str:
    """JUnit XML in the shape Jenkins' JUnit publisher consumes."""
    summary = summarize(results)
    suite = Element("testsuite", {
        "name": suite_name, "tests": str(summary["total"]),
        "failures": str(summary["failed"] + summary["undefined"]),
        "skipped": str(summary["skipped"]),
        "time": f"{sum(r.duration_s for r in results):.3f}"})
    for r in results:
        case = SubElement(suite, "testcase", {
            "classname": r.feature, "name": r.scenario,
            "time": f"{r.duration_s:.3f}"})
        if r.status in ("failed", "undefined"):
            failure = SubElement(case, "failure",
                                 {"message": r.error or r.status})
            failure.text = (f"{r.status} after {r.attempts} attempt(s): "
                            f"{r.error}")
        elif r.status == "skipped":
            SubElement(case, "skipped")
    return tostring(suite, encoding="unicode", xml_declaration=True)
