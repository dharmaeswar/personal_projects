"""CI/CD pipeline runs and quality gates for a developer portal.

A run records unit, integration and end-to-end test counts plus coverage
and open critical vulnerabilities. The quality gate enforces the portal's
release rules and names every rule that failed. All data is synthetic.
"""

MIN_COVERAGE_PCT = 80


class GateError(ValueError):
    """Raised when a pipeline run record is malformed."""


def _count(value, field):
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise GateError("%s must be a non-negative integer" % field)
    return value


class PipelineRun:
    """One CI run for one service, with per-stage test counts."""

    def __init__(self, service, run_id, unit=None, integration=None,
                 e2e=None, coverage_pct=0, critical_vulns=0):
        self.service = service
        self.run_id = run_id
        unit = unit or {}
        integration = integration or {}
        e2e = e2e or {}
        self.unit_passed = _count(unit.get("passed", 0), "unit.passed")
        self.unit_failed = _count(unit.get("failed", 0), "unit.failed")
        self.integration_passed = _count(
            integration.get("passed", 0), "integration.passed")
        self.integration_failed = _count(
            integration.get("failed", 0), "integration.failed")
        self.e2e_passed = _count(e2e.get("passed", 0), "e2e.passed")
        self.e2e_failed = _count(e2e.get("failed", 0), "e2e.failed")
        if not 0 <= coverage_pct <= 100:
            raise GateError("coverage_pct must be between 0 and 100")
        self.coverage_pct = coverage_pct
        self.critical_vulns = _count(critical_vulns, "critical_vulns")

    def total_passed(self):
        """Tests passed across unit, integration and end-to-end stages."""
        return self.unit_passed + self.integration_passed + self.e2e_passed

    def total_failed(self):
        """Tests failed across unit, integration and end-to-end stages."""
        return self.unit_failed + self.integration_failed + self.e2e_failed

    def to_dict(self):
        """Serialise the run to plain JSON-ready data."""
        return {
            "service": self.service,
            "run_id": self.run_id,
            "unit": {"passed": self.unit_passed, "failed": self.unit_failed},
            "integration": {
                "passed": self.integration_passed,
                "failed": self.integration_failed,
            },
            "e2e": {"passed": self.e2e_passed, "failed": self.e2e_failed},
            "coverage_pct": self.coverage_pct,
            "critical_vulns": self.critical_vulns,
        }


class QualityGate:
    """Release gate: zero failed tests, coverage floor, zero critical vulns."""

    def __init__(self, min_coverage_pct=MIN_COVERAGE_PCT):
        self.min_coverage_pct = min_coverage_pct

    def evaluate(self, run):
        """Return {'verdict': 'PASS'|'FAIL', 'failed_rules': [...]}."""
        failed = []
        if run.total_failed() > 0:
            failed.append(
                "failed-tests: %d test(s) failed" % run.total_failed())
        if run.coverage_pct < self.min_coverage_pct:
            failed.append(
                "coverage: %d%% below %d%% floor"
                % (run.coverage_pct, self.min_coverage_pct))
        if run.critical_vulns > 0:
            failed.append(
                "vulnerabilities: %d critical open" % run.critical_vulns)
        return {"verdict": "FAIL" if failed else "PASS", "failed_rules": failed}
