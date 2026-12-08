"""Data-quality framework: rule sets, scoring, remediation, escalation.

Implements the data-quality capability the platform was missing: a
rule-based framework that scores a dataset across the six standard
dimensions — accuracy, completeness, timeliness, validity, consistency,
uniqueness — and turns failures into remediation tickets with an
escalation model.

Local simulation: rules run against the in-memory ``Dataset.rows`` of
the catalog (see ``catalog.py``). In a real deployment the same rule
definitions would be compiled to SQL and executed against Snowflake /
Postgres; here the checks run in Python so the demo works anywhere
with system Python. All data is synthetic and seeded in the demo.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Callable, Dict, List, Optional, Sequence

DIMENSIONS = (
    "accuracy",
    "completeness",
    "timeliness",
    "validity",
    "consistency",
    "uniqueness",
)

# Check kinds, one per dimension by default. A rule names its kind and
# the parameters the check needs; ``evaluate`` dispatches on the kind.
CHECK_KINDS = (
    "not_null",       # completeness: value present and non-blank
    "in_range",       # accuracy: numeric value inside [low, high]
    "in_set",         # accuracy: value is one of the allowed values
    "matches_regex",  # validity: string value matches the pattern
    "fresh",          # timeliness: timestamp no older than max_age_hours
    "cross_column",   # consistency: row predicate over two columns holds
    "unique",         # uniqueness: no duplicate value in the column
)

PASS_THRESHOLD = 0.95   # dimension score at/above this is Pass
WATCH_THRESHOLD = 0.80  # dimension score at/above this is Watch, below is Fail


@dataclass
class QualityRule:
    """One data-quality rule on one dataset column.

    ``params`` depends on ``kind``:
    - not_null: no params
    - in_range: ``low``, ``high`` (inclusive)
    - in_set: ``allowed`` (sequence of values)
    - matches_regex: ``pattern``
    - fresh: ``max_age_hours``; rows are checked against ``reference_time``
    - cross_column: ``predicate`` — a callable taking a row dict
    - unique: no params
    """

    rule_id: str
    dataset: str
    column: str
    dimension: str
    kind: str
    threshold: float = 0.95  # minimum pass rate for this rule to pass
    severity: str = "major"  # minor | major | critical
    weight: float = 1.0
    params: Dict[str, object] = field(default_factory=dict)
    description: str = ""

    def __post_init__(self) -> None:
        if self.dimension not in DIMENSIONS:
            raise ValueError(f"unknown dimension {self.dimension!r}; expected one of {DIMENSIONS}")
        if self.kind not in CHECK_KINDS:
            raise ValueError(f"unknown check kind {self.kind!r}; expected one of {CHECK_KINDS}")
        if not 0.0 < self.threshold <= 1.0:
            raise ValueError(f"threshold must be in (0, 1], got {self.threshold}")
        if self.severity not in ("minor", "major", "critical"):
            raise ValueError(f"unknown severity {self.severity!r}")
        if self.weight <= 0:
            raise ValueError(f"weight must be positive, got {self.weight}")


@dataclass
class RuleResult:
    """Outcome of running one rule over a dataset's rows."""

    rule: QualityRule
    checked: int
    passed: int
    failures: List[Dict[str, object]] = field(default_factory=list)

    @property
    def pass_rate(self) -> float:
        return self.passed / self.checked if self.checked else 1.0

    @property
    def passed_rule(self) -> bool:
        return self.pass_rate >= self.rule.threshold


@dataclass
class DimensionScore:
    """Weighted score for one dimension of one dataset."""

    dimension: str
    score: float  # 0..1 weighted pass rate across the dimension's rules
    rules_run: int
    rules_passed: int

    @property
    def grade(self) -> str:
        if self.score >= PASS_THRESHOLD:
            return "Pass"
        if self.score >= WATCH_THRESHOLD:
            return "Watch"
        return "Fail"


@dataclass
class DatasetQuality:
    """Full quality picture for one dataset."""

    dataset: str
    owner_team: str
    overall_score: float
    dimensions: List[DimensionScore]
    rule_results: List[RuleResult]

    @property
    def grade(self) -> str:
        if self.overall_score >= PASS_THRESHOLD:
            return "Pass"
        if self.overall_score >= WATCH_THRESHOLD:
            return "Watch"
        return "Fail"

    @property
    def failing_rules(self) -> List[RuleResult]:
        return [r for r in self.rule_results if not r.passed_rule]


@dataclass
class Remediation:
    """A remediation ticket opened for a failing rule."""

    ticket_id: str
    rule_id: str
    dataset: str
    owner_team: str
    severity: str
    pass_rate: float
    threshold: float
    status: str = "open"  # open | in_progress | resolved
    escalation_level: str = "data_owner"  # data_owner | steward | governance_council
    days_open: int = 0

    SLA_DAYS = {"minor": 30, "major": 14, "critical": 3}

    def age(self, days: int) -> "Remediation":
        self.days_open = days
        return self

    def escalate(self) -> "Remediation":
        """Escalation model: breach the severity SLA and the ticket moves
        one level up — data owner -> steward -> governance council."""
        if self.days_open > self.SLA_DAYS[self.severity]:
            if self.escalation_level == "data_owner":
                self.escalation_level = "steward"
            elif self.escalation_level == "steward":
                self.escalation_level = "governance_council"
        return self


def _check_row(rule: QualityRule, row: Dict[str, object],
               reference_time: Optional[datetime]) -> bool:
    value = row.get(rule.column)
    kind = rule.kind
    if kind == "not_null":
        return value is not None and str(value).strip() != ""
    if kind == "in_range":
        if value is None:
            return False
        return float(rule.params["low"]) <= float(value) <= float(rule.params["high"])
    if kind == "in_set":
        return value in rule.params["allowed"]  # type: ignore[operator]
    if kind == "matches_regex":
        if value is None:
            return False
        return re.search(str(rule.params["pattern"]), str(value)) is not None
    if kind == "fresh":
        if value is None or reference_time is None:
            return False
        ts = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
        return reference_time - ts <= timedelta(hours=float(rule.params["max_age_hours"]))
    if kind == "cross_column":
        predicate: Callable[[Dict[str, object]], bool] = rule.params["predicate"]  # type: ignore[assignment]
        return bool(predicate(row))
    if kind == "unique":
        return True  # uniqueness is evaluated across the whole column, not per row
    raise ValueError(f"unhandled check kind {kind!r}")


def evaluate_rule(rule: QualityRule, rows: Sequence[Dict[str, object]],
                  reference_time: Optional[datetime] = None) -> RuleResult:
    """Run one rule over a dataset's rows; returns pass counts and the
    failing rows (capped at 5, so a bad column does not flood the report)."""
    result = RuleResult(rule=rule, checked=len(rows), passed=0)
    if rule.kind == "unique":
        counts: Dict[object, int] = {}
        for row in rows:
            counts[row.get(rule.column)] = counts.get(row.get(rule.column), 0) + 1
        for idx, row in enumerate(rows):
            value = row.get(rule.column)
            if counts[value] > 1:
                if len(result.failures) < 5:
                    first = next(i for i, r in enumerate(rows) if r.get(rule.column) == value)
                    result.failures.append({"row": idx, "value": value,
                                            "first_seen_row": first})
        result.passed = sum(1 for row in rows if counts[row.get(rule.column)] == 1)
        return result
    for idx, row in enumerate(rows):
        if _check_row(rule, row, reference_time):
            result.passed += 1
        elif len(result.failures) < 5:
            result.failures.append({"row": idx, "value": row.get(rule.column)})
    return result


def score_dataset(dataset_name: str, owner_team: str,
                  rows: Sequence[Dict[str, object]], rules: Sequence[QualityRule],
                  reference_time: Optional[datetime] = None) -> DatasetQuality:
    """Score one dataset: per-rule results, per-dimension weighted scores,
    and the overall weighted score across every rule."""
    results = [evaluate_rule(r, rows, reference_time) for r in rules]
    dimensions: List[DimensionScore] = []
    total_weight = 0.0
    weighted_sum = 0.0
    for dim in DIMENSIONS:
        dim_results = [r for r in results if r.rule.dimension == dim]
        if not dim_results:
            continue
        dim_weight = sum(r.rule.weight for r in dim_results)
        dim_score = sum(r.pass_rate * r.rule.weight for r in dim_results) / dim_weight
        dimensions.append(DimensionScore(
            dimension=dim,
            score=dim_score,
            rules_run=len(dim_results),
            rules_passed=sum(1 for r in dim_results if r.passed_rule),
        ))
        total_weight += dim_weight
        weighted_sum += dim_score * dim_weight
    overall = weighted_sum / total_weight if total_weight else 1.0
    return DatasetQuality(
        dataset=dataset_name,
        owner_team=owner_team,
        overall_score=overall,
        dimensions=dimensions,
        rule_results=results,
    )


def open_remediations(quality: DatasetQuality) -> List[Remediation]:
    """One remediation ticket per failing rule. Critical-severity failures
    start escalated to the steward; everything else starts with the data
    owner. Returns tickets in rule order."""
    tickets: List[Remediation] = []
    for i, result in enumerate(quality.failing_rules, start=1):
        tickets.append(Remediation(
            ticket_id=f"DQ-{quality.dataset}-{i:02d}",
            rule_id=result.rule.rule_id,
            dataset=quality.dataset,
            owner_team=quality.owner_team,
            severity=result.rule.severity,
            pass_rate=result.pass_rate,
            threshold=result.rule.threshold,
            escalation_level="steward" if result.rule.severity == "critical" else "data_owner",
        ))
    return tickets
