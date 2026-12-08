"""QA spec-conformance checks for served ad responses.

FreeWheel-style delivery spec: before a served ad response ships, QA
checks it against the written delivery spec — required fields, allowed
formats, creative duration bounds, tracking URLs, budget and bid
limits, targeting completeness and frequency caps. Each rule has a
stable id (SPEC-01 … SPEC-08) so a failure names the rule, the field
and the offending value — the same shape a QA test-results document
carries, and the same check a QA engineer runs to decide whether an
application fits its specification and technical requirements.

Everything is plain Python, standard library only, on seeded synthetic
responses. No real ad server, creative or campaign data is involved.
"""

from __future__ import annotations

from dataclasses import dataclass, field

ALLOWED_FORMATS = {"display", "video", "native"}
VIDEO_MIN_DURATION_SEC = 5
VIDEO_MAX_DURATION_SEC = 120
MAX_BID_CPC_USD = 50.00
REQUIRED_FIELDS = (
    "ad_id",
    "campaign_id",
    "creative_id",
    "format",
    "duration_sec",
    "tracking_urls",
)
TARGETING_KEYS = {"geo", "device", "channel", "audience"}


@dataclass(frozen=True)
class Violation:
    """One failed rule: stable id, field, and a plain-language message."""

    rule: str
    field: str
    message: str


@dataclass
class ConformanceResult:
    """The verdict for one served ad response."""

    response_id: str
    passed: bool
    violations: list[Violation] = field(default_factory=list)

    @property
    def failed_rules(self) -> list[str]:
        return [v.rule for v in self.violations]


def _is_non_empty_str(value: object) -> bool:
    return isinstance(value, str) and value.strip() != "" and value == value.strip()


def check_response(response: dict, spec: dict | None = None) -> ConformanceResult:
    """Check one served ad response against the delivery spec.

    ``spec`` overrides the defaults above (formats, duration bounds,
    max bid). Missing or mistyped fields are violations, never crashes:
    a response that cannot even be read fails SPEC-01 / SPEC-08 and
    the remaining rules are skipped for the fields they cannot judge.
    """
    cfg = {
        "formats": ALLOWED_FORMATS,
        "video_min": VIDEO_MIN_DURATION_SEC,
        "video_max": VIDEO_MAX_DURATION_SEC,
        "max_bid": MAX_BID_CPC_USD,
    }
    if spec:
        cfg.update(spec)

    response_id = response.get("ad_id") if isinstance(response, dict) else None
    response_id = response_id if _is_non_empty_str(response_id) else "<unknown>"
    violations: list[Violation] = []

    if not isinstance(response, dict):
        violations.append(
            Violation("SPEC-01", "response", "response is not a mapping")
        )
        return ConformanceResult(response_id, False, violations)

    # SPEC-01 — required fields present and non-empty.
    missing = [f for f in REQUIRED_FIELDS if f not in response or response[f] is None]
    for f in missing:
        violations.append(Violation("SPEC-01", f, f"required field '{f}' is missing"))
    if missing:
        return ConformanceResult(response_id, False, violations)

    # SPEC-08 — ids are non-empty strings without surrounding whitespace.
    for f in ("ad_id", "campaign_id", "creative_id"):
        if not _is_non_empty_str(response[f]):
            violations.append(
                Violation("SPEC-08", f, f"'{f}' must be a non-empty string")
            )

    # SPEC-02 — format allowlist.
    fmt = response["format"]
    format_ok = fmt in cfg["formats"]
    if not format_ok:
        violations.append(
            Violation(
                "SPEC-02",
                "format",
                f"format '{fmt}' is not one of {sorted(cfg['formats'])}",
            )
        )

    # SPEC-03 — duration bounds: video 5–120 s; display/native carry 0.
    duration = response["duration_sec"]
    if not isinstance(duration, (int, float)) or isinstance(duration, bool):
        violations.append(
            Violation("SPEC-03", "duration_sec", "duration_sec must be a number")
        )
    elif format_ok and fmt == "video":
        if not (cfg["video_min"] <= duration <= cfg["video_max"]):
            violations.append(
                Violation(
                    "SPEC-03",
                    "duration_sec",
                    f"video duration {duration}s is outside "
                    f"{cfg['video_min']}–{cfg['video_max']}s",
                )
            )
    elif format_ok:
        if duration != 0:
            violations.append(
                Violation(
                    "SPEC-03",
                    "duration_sec",
                    f"{fmt} creative must carry duration_sec 0, got {duration}",
                )
            )

    # SPEC-04 — tracking URLs: non-empty list, http(s) only.
    urls = response["tracking_urls"]
    if not isinstance(urls, list) or not urls:
        violations.append(
            Violation(
                "SPEC-04", "tracking_urls", "tracking_urls must be a non-empty list"
            )
        )
    else:
        for url in urls:
            if not isinstance(url, str) or not url.startswith(
                ("http://", "https://")
            ):
                violations.append(
                    Violation(
                        "SPEC-04",
                        "tracking_urls",
                        f"tracking URL '{url}' must start with http:// or https://",
                    )
                )

    # SPEC-05 — budget and bid limits.
    budget = response.get("daily_budget_usd")
    if budget is not None:
        if not isinstance(budget, (int, float)) or isinstance(budget, bool) or budget <= 0:
            violations.append(
                Violation(
                    "SPEC-05",
                    "daily_budget_usd",
                    f"daily budget must be a positive number, got {budget!r}",
                )
            )
    bid = response.get("bid_cpc_usd")
    if bid is not None:
        if (
            not isinstance(bid, (int, float))
            or isinstance(bid, bool)
            or bid <= 0
            or bid > cfg["max_bid"]
        ):
            violations.append(
                Violation(
                    "SPEC-05",
                    "bid_cpc_usd",
                    f"bid must be over 0 and at most ${cfg['max_bid']:.2f}, got {bid!r}",
                )
            )

    # SPEC-06 — targeting names at least one dimension.
    targeting = response.get("targeting")
    if targeting is not None:
        if not isinstance(targeting, dict) or not (set(targeting) & TARGETING_KEYS):
            violations.append(
                Violation(
                    "SPEC-06",
                    "targeting",
                    "targeting must name at least one of "
                    + ", ".join(sorted(TARGETING_KEYS)),
                )
            )

    # SPEC-07 — frequency cap, when present, is an int >= 1.
    cap = response.get("frequency_cap")
    if cap is not None:
        if not isinstance(cap, int) or isinstance(cap, bool) or cap < 1:
            violations.append(
                Violation(
                    "SPEC-07",
                    "frequency_cap",
                    f"frequency cap must be an integer of at least 1, got {cap!r}",
                )
            )

    return ConformanceResult(response_id, not violations, violations)


def check_batch(responses: list[dict], spec: dict | None = None) -> dict:
    """Check a batch of responses; returns the QA summary for the run."""
    results = [check_response(r, spec) for r in responses]
    by_rule: dict[str, int] = {}
    for result in results:
        for rule in result.failed_rules:
            by_rule[rule] = by_rule.get(rule, 0) + 1
    passed = sum(1 for r in results if r.passed)
    return {
        "total": len(results),
        "passed": passed,
        "failed": len(results) - passed,
        "violations_by_rule": dict(sorted(by_rule.items())),
        "results": results,
    }


def render_report(summary: dict) -> str:
    """Render the batch summary as a plain-text QA test-results report."""
    lines = [
        "SPEC CONFORMANCE REPORT — served ad responses",
        f"Responses checked: {summary['total']}",
        f"Passed: {summary['passed']}   Failed: {summary['failed']}",
        "Violations by rule:",
    ]
    if summary["violations_by_rule"]:
        for rule, count in summary["violations_by_rule"].items():
            lines.append(f"  {rule}: {count}")
    else:
        lines.append("  none")
    lines.append("")
    for result in summary["results"]:
        status = "PASS" if result.passed else "FAIL"
        lines.append(f"[{status}] {result.response_id}")
        for v in result.violations:
            lines.append(f"  {v.rule} ({v.field}): {v.message}")
    return "\n".join(lines) + "\n"
