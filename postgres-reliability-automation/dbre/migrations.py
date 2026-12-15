"""Schema migration planning and index advice over synthetic metadata.

Added Dec 15, 2026 for a CPE-style internal-platform role: the schema side
of PostgreSQL ownership (versioned migrations, safe rollout order, index
recommendations) next to the health/backup/drill checks. Pure functions
over synthetic migration and query-stat records — no live database, no SQL
is executed; generated DDL is returned as text for review.
"""
from dataclasses import dataclass, field

DESTRUCTIVE_MARKERS = ("drop table", "drop column", "truncate", "delete from")


@dataclass
class Migration:
    version: int
    name: str
    up_sql: str
    down_sql: str = ""
    destructive: bool = False


@dataclass
class ValidationReport:
    ok: bool
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)


def _looks_destructive(sql: str) -> bool:
    lowered = sql.lower()
    return any(marker in lowered for marker in DESTRUCTIVE_MARKERS)


def validate_migrations(migrations, allow_destructive=False) -> ValidationReport:
    """Check ordering, duplicates, reversibility and destructive steps."""
    report = ValidationReport(ok=True)
    versions = [m.version for m in migrations]
    if versions != sorted(versions):
        report.errors.append("migrations are not in ascending version order")
    seen = set()
    for m in migrations:
        if m.version in seen:
            report.errors.append(f"duplicate migration version {m.version}")
        seen.add(m.version)
        if not m.up_sql.strip():
            report.errors.append(f"migration {m.version} ({m.name}) has empty up_sql")
        if not m.down_sql.strip():
            report.warnings.append(
                f"migration {m.version} ({m.name}) has no down_sql: irreversible"
            )
        destructive = m.destructive or _looks_destructive(m.up_sql)
        if destructive and not allow_destructive:
            report.errors.append(
                f"migration {m.version} ({m.name}) is destructive; "
                "pass allow_destructive=True after review"
            )
    if versions:
        expected = set(range(min(versions), max(versions) + 1))
        for gap in sorted(expected - set(versions)):
            report.warnings.append(f"missing migration version {gap} (gap in sequence)")
    report.ok = not report.errors
    return report


def plan_migrations(migrations, applied_versions, target_version=None):
    """Return the pending migrations to apply, in version order.

    Already-applied versions are skipped; ``target_version`` caps how far
    the plan goes. Raises ValueError if an applied version is unknown, so a
    drifted database is caught instead of silently planned around.
    """
    known = {m.version for m in migrations}
    unknown = set(applied_versions) - known
    if unknown:
        raise ValueError(f"applied versions not in migration set: {sorted(unknown)}")
    pending = [
        m
        for m in sorted(migrations, key=lambda m: m.version)
        if m.version not in set(applied_versions)
        and (target_version is None or m.version <= target_version)
    ]
    return {
        "pending": [(m.version, m.name) for m in pending],
        "already_applied": sorted(applied_versions),
        "target_version": target_version,
        "steps": len(pending),
    }


def rollback_plan(migrations, applied_versions, to_version):
    """Down-steps to roll back to ``to_version``, newest first.

    Fails loudly (ValueError) when any step in the range is irreversible.
    """
    by_version = {m.version: m for m in migrations}
    steps = []
    for version in sorted(applied_versions, reverse=True):
        if version <= to_version:
            break
        migration = by_version.get(version)
        if migration is None:
            raise ValueError(f"applied version {version} not in migration set")
        if not migration.down_sql.strip():
            raise ValueError(
                f"migration {version} ({migration.name}) is irreversible; "
                "cannot roll back past it"
            )
        steps.append((version, migration.name, migration.down_sql))
    return {"rollback_to": to_version, "steps": steps, "count": len(steps)}


@dataclass
class QueryStat:
    table: str
    column: str
    seq_scans: int
    row_estimate: int
    distinct_values: int


def recommend_index(stat: QueryStat, min_seq_scans=100, min_rows=10000):
    """Recommend a concurrent B-tree index from synthetic query stats.

    Only recommends when sequential scans are frequent, the table is big
    enough for an index to pay off, and the column is selective (distinct
    values at least 1% of rows). Returns None otherwise, with the reason
    available from :func:`index_advice`.
    """
    advice = index_advice(stat, min_seq_scans=min_seq_scans, min_rows=min_rows)
    return advice["ddl"]


def index_advice(stat: QueryStat, min_seq_scans=100, min_rows=10000):
    selectivity = stat.distinct_values / stat.row_estimate if stat.row_estimate else 0.0
    if stat.seq_scans < min_seq_scans:
        return {"ddl": None, "reason": f"only {stat.seq_scans} seq scans (< {min_seq_scans})"}
    if stat.row_estimate < min_rows:
        return {"ddl": None, "reason": f"table too small ({stat.row_estimate} rows)"}
    if selectivity < 0.01:
        return {
            "ddl": None,
            "reason": f"low selectivity ({selectivity:.4f}); index would not help",
        }
    ddl = (
        f"CREATE INDEX CONCURRENTLY idx_{stat.table}_{stat.column} "
        f"ON {stat.table} ({stat.column});"
    )
    return {"ddl": ddl, "reason": f"selectivity {selectivity:.2f}, {stat.seq_scans} seq scans"}


def pgvector_index_ddl(table, column, dimensions, metric="cosine"):
    """HNSW index DDL for a pgvector embedding column (text only)."""
    ops = {"cosine": "vector_cosine_ops", "l2": "vector_l2_ops", "ip": "vector_ip_ops"}
    if metric not in ops:
        raise ValueError(f"unknown metric {metric!r}; use one of {sorted(ops)}")
    if dimensions <= 0:
        raise ValueError("dimensions must be positive")
    return (
        f"CREATE INDEX CONCURRENTLY idx_{table}_{column}_hnsw "
        f"ON {table} USING hnsw ({column} {ops[metric]}); "
        f"-- embedding dimension {dimensions}"
    )


SAMPLE_MIGRATIONS = [
    Migration(1, "create_knowledge_base", "CREATE TABLE kb_docs (id bigint PRIMARY KEY, title text);",
              "DROP TABLE kb_docs;"),
    Migration(2, "add_kb_embedding", "ALTER TABLE kb_docs ADD COLUMN embedding vector(1536);",
              "ALTER TABLE kb_docs DROP COLUMN embedding;"),
    Migration(3, "index_kb_title", "CREATE INDEX CONCURRENTLY idx_kb_docs_title ON kb_docs (title);",
              "DROP INDEX idx_kb_docs_title;"),
]
