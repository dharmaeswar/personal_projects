"""Dataset profiling: structure, formats, distributions, relationships.

Before any mapping or test work starts, a dataset is profiled so its
shape is known instead of assumed. For every column the profiler reports
the inferred type, null rate, distinct count, numeric range and mean,
and the most common values; columns that look wrong (high null rate,
values outside an expected set, a constant column, a key that is not
unique) get a plain-language anomaly note an analyst can act on.
"""

from collections import Counter
from dataclasses import dataclass, field

NULL_RATE_FLAG = 0.05  # columns missing more than 5% of values get flagged


@dataclass
class ColumnProfile:
    name: str
    inferred_type: str
    rows: int
    nulls: int
    distinct: int
    minimum: object = None
    maximum: object = None
    mean: object = None
    top_values: list = field(default_factory=list)
    anomalies: list = field(default_factory=list)

    @property
    def null_rate(self) -> float:
        return self.nulls / self.rows if self.rows else 0.0


def _infer_type(values) -> str:
    kinds = set()
    for v in values:
        if v is None:
            continue
        if isinstance(v, bool):
            kinds.add("bool")
        elif isinstance(v, int):
            kinds.add("int")
        elif isinstance(v, float):
            kinds.add("float")
        else:
            kinds.add("str")
    if not kinds:
        return "empty"
    if kinds <= {"int", "float"}:
        return "float" if "float" in kinds else "int"
    if len(kinds) == 1:
        return kinds.pop()
    return "mixed"


def profile_column(name, rows, expected_values=None) -> ColumnProfile:
    values = [r.get(name) for r in rows]
    present = [v for v in values if v is not None]
    profile = ColumnProfile(
        name=name,
        inferred_type=_infer_type(values),
        rows=len(rows),
        nulls=len(values) - len(present),
        distinct=len(set(present)),
    )
    if profile.inferred_type in ("int", "float") and present:
        profile.minimum = min(present)
        profile.maximum = max(present)
        profile.mean = round(sum(present) / len(present), 4)
    if present:
        profile.top_values = Counter(present).most_common(3)
    if profile.null_rate > NULL_RATE_FLAG:
        profile.anomalies.append(
            f"null rate {profile.null_rate:.1%} is above the "
            f"{NULL_RATE_FLAG:.0%} review threshold")
    if profile.rows and profile.distinct == 1 and profile.nulls == 0:
        profile.anomalies.append("column is constant across all rows")
    if expected_values is not None:
        unexpected = sorted({v for v in present if v not in expected_values},
                            key=str)
        if unexpected:
            profile.anomalies.append(
                f"values outside the expected set: {unexpected}")
    return profile


def profile_table(rows, expected=None) -> list:
    """Profile every column of a table (list of dict rows).

    `expected` optionally maps a column name to the set of values it is
    allowed to hold; anything else is reported as an anomaly.
    """
    expected = expected or {}
    columns = []
    for row in rows:
        for key in row:
            if key not in columns:
                columns.append(key)
    return [profile_column(c, rows, expected.get(c)) for c in columns]


def key_candidates(rows) -> list:
    """Columns that could serve as a key: fully populated and unique."""
    if not rows:
        return []
    candidates = []
    for column in rows[0]:
        values = [r.get(column) for r in rows]
        if all(v is not None for v in values) and len(set(values)) == len(values):
            candidates.append(column)
    return candidates
