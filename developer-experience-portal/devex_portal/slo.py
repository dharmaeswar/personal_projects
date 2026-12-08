"""Service-level objectives and load-test summaries for a developer portal.

Checks observed latency and error rate against per-service targets and
summarises a load-test run against its SLA. All data is synthetic.
"""


class SloError(ValueError):
    """Raised when an SLO observation or target is malformed."""


def _non_negative(value, field):
    if not isinstance(value, (int, float)) or isinstance(value, bool) or value < 0:
        raise SloError("%s must be a non-negative number" % field)
    return value


class SloChecker:
    """Checks p95 latency and error rate against a service's targets."""

    def __init__(self, p95_ms_target, error_rate_pct_target):
        self.p95_ms_target = _non_negative(p95_ms_target, "p95_ms_target")
        self.error_rate_pct_target = _non_negative(
            error_rate_pct_target, "error_rate_pct_target")

    def check(self, p95_ms, error_rate_pct):
        """Return per-metric PASS/FAIL and an overall verdict."""
        p95_ms = _non_negative(p95_ms, "p95_ms")
        error_rate_pct = _non_negative(error_rate_pct, "error_rate_pct")
        latency_ok = p95_ms <= self.p95_ms_target
        errors_ok = error_rate_pct <= self.error_rate_pct_target
        return {
            "latency": {
                "observed_ms": p95_ms,
                "target_ms": self.p95_ms_target,
                "verdict": "PASS" if latency_ok else "FAIL",
            },
            "error_rate": {
                "observed_pct": error_rate_pct,
                "target_pct": self.error_rate_pct_target,
                "verdict": "PASS" if errors_ok else "FAIL",
            },
            "verdict": "PASS" if latency_ok and errors_ok else "FAIL",
        }


def load_test_summary(requests, p95_ms, errors, sla_p95_ms, sla_max_error_pct):
    """Summarise a load-test run: throughput, p95 and SLA verdict."""
    requests = _non_negative(requests, "requests")
    errors = _non_negative(errors, "errors")
    if errors > requests:
        raise SloError("errors cannot exceed requests")
    error_pct = (100.0 * errors / requests) if requests else 0.0
    sla_ok = p95_ms <= sla_p95_ms and error_pct <= sla_max_error_pct
    return {
        "requests": requests,
        "errors": errors,
        "error_pct": round(error_pct, 2),
        "p95_ms": p95_ms,
        "sla_p95_ms": sla_p95_ms,
        "sla_max_error_pct": sla_max_error_pct,
        "verdict": "PASS" if sla_ok else "FAIL",
    }
