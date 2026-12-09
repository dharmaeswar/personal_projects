"""Query planning and execution over the docstore cluster.

A small, deterministic SQL-like layer on top of the storage engine:

- ``Query`` — a filter / projection / limit request over documents that
  are plain dicts (one document per key).
- ``Index`` — a secondary index on one document field, built by scanning
  the cluster once: field value -> sorted list of keys.
- ``plan_query`` — a cost-based planner. It represents the plan as a
  logical operator tree (SCAN / INDEX_LOOKUP / FILTER / PROJECT /
  LIMIT) and picks the cheaper access path: a full scan costs one unit
  per key in the cluster, an index lookup costs one probe plus one unit
  per matching key. The plan is inspectable with ``explain()`` before
  it runs, so a bad plan is visible instead of silent.
- ``execute`` — runs a plan against the cluster with quorum reads.

Everything is seeded and deterministic: no wall clock, no network.
"""

from .cluster import QuorumUnavailableError


class QueryError(Exception):
    """Raised for a malformed query or an unsupported operator."""


SUPPORTED_OPS = ("==", "!=", ">", "<", ">=", "<=")


def _matches(doc, field, op, value):
    """Evaluate one predicate against one document dict."""
    if not isinstance(doc, dict) or field not in doc:
        return False
    actual = doc[field]
    if op == "==":
        return actual == value
    if op == "!=":
        return actual != value
    if op == ">":
        return actual > value
    if op == "<":
        return actual < value
    if op == ">=":
        return actual >= value
    if op == "<=":
        return actual <= value
    raise QueryError(f"unsupported operator {op!r}")


class Query:
    """A filter / projection / limit request.

    ``filter`` is ``{"field": str, "op": str, "value": any}`` or None
    (match every document). ``projection`` is a list of field names to
    keep, or None for the whole document. ``limit`` caps rows returned.
    """

    def __init__(self, filter=None, projection=None, limit=None):
        if filter is not None:
            if set(filter) != {"field", "op", "value"}:
                raise QueryError("filter must have field, op, value")
            if filter["op"] not in SUPPORTED_OPS:
                raise QueryError(f"unsupported operator {filter['op']!r}")
        if limit is not None and (not isinstance(limit, int) or limit < 0):
            raise QueryError("limit must be a non-negative integer")
        self.filter = filter
        self.projection = list(projection) if projection else None
        self.limit = limit

    def __repr__(self):
        return (
            f"Query(filter={self.filter!r}, "
            f"projection={self.projection!r}, limit={self.limit!r})"
        )


class Index:
    """A secondary index on one document field.

    Built by one scan of the cluster; maps each field value to the
    sorted list of keys whose document carries that value. Documents
    missing the field are not indexed. Rebuild after writes — the
    index is a snapshot, not a live view.
    """

    def __init__(self, field, entries):
        self.field = field
        self.entries = entries  # value -> sorted [key, ...]

    @classmethod
    def build(cls, cluster, field):
        entries = {}
        for key in cluster.all_keys():
            doc = cluster.get(key)
            if isinstance(doc, dict) and field in doc:
                entries.setdefault(doc[field], []).append(key)
        for keys in entries.values():
            keys.sort()
        return cls(field, entries)

    def lookup(self, op, value):
        """Keys matching ``field <op> value`` under this index."""
        if op == "==":
            return list(self.entries.get(value, []))
        if op == "!=":
            return sorted(
                key for val, keys in self.entries.items()
                if val != value for key in keys
            )
        matched = []
        for val, keys in self.entries.items():
            if _matches({"f": val}, "f", op, value):
                matched.extend(keys)
        return sorted(matched)

    def __len__(self):
        return sum(len(keys) for keys in self.entries.values())


class Plan:
    """A logical execution plan: operators plus an estimated cost."""

    def __init__(self, operators, estimated_cost, access_path):
        self.operators = operators  # list of operator names, top first
        self.estimated_cost = estimated_cost
        self.access_path = access_path  # "index" or "full_scan"

    def explain(self):
        lines = [f"cost={self.estimated_cost} access={self.access_path}"]
        for i, op in enumerate(self.operators):
            lines.append("  " * i + f"-> {op}")
        return "\n".join(lines)


def plan_query(cluster, query, indexes=None):
    """Cost-based plan choice for ``query`` over ``cluster``.

    Full scan costs one unit per key. An index lookup costs one probe
    plus one unit per matching key. The cheaper path wins; ties go to
    the index, which also avoids reading every document.
    """
    indexes = indexes or []
    total_keys = len(cluster.all_keys())
    operators = []
    access_path = "full_scan"
    cost = total_keys
    if query.filter is not None:
        operators.append(
            f"FILTER {query.filter['field']} "
            f"{query.filter['op']} {query.filter['value']!r}"
        )
    best_index = None
    best_match = None
    if query.filter is not None:
        for index in indexes:
            if index.field != query.filter["field"]:
                continue
            matched = index.lookup(query.filter["op"], query.filter["value"])
            index_cost = 1 + len(matched)
            if best_match is None or index_cost < cost:
                best_index, best_match, cost = index, matched, index_cost
    if best_index is not None:
        access_path = "index"
        operators.insert(
            0,
            f"INDEX_LOOKUP {best_index.field} "
            f"({len(best_match)} keys)",
        )
    else:
        operators.insert(0, f"SCAN ({total_keys} keys)")
    if query.projection is not None:
        operators.append(f"PROJECT {', '.join(query.projection)}")
    if query.limit is not None:
        operators.append(f"LIMIT {query.limit}")
    return Plan(operators, cost, access_path)


def execute(cluster, plan, query, indexes=None):
    """Run ``plan`` for ``query`` against ``cluster``.

    Returns a list of ``(key, row)`` pairs in key order. A document
    that is not a dict, or that misses a projected field, is skipped
    rather than returned half-formed.
    """
    indexes = indexes or []
    rows = []
    if plan.access_path == "index" and query.filter is not None:
        index = next(
            i for i in indexes if i.field == query.filter["field"]
        )
        keys = index.lookup(query.filter["op"], query.filter["value"])
    else:
        keys = cluster.all_keys()
    for key in sorted(keys):
        try:
            doc = cluster.get(key)
        except QuorumUnavailableError:
            continue
        if doc is None or not isinstance(doc, dict):
            continue
        if query.filter is not None:
            if not _matches(
                doc,
                query.filter["field"],
                query.filter["op"],
                query.filter["value"],
            ):
                continue
        if query.projection is not None:
            if any(field not in doc for field in query.projection):
                continue
            row = {field: doc[field] for field in query.projection}
        else:
            row = dict(doc)
        rows.append((key, row))
        if query.limit is not None and len(rows) >= query.limit:
            break
    return rows
