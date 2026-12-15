import sys, pathlib
import pytest
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
from dbre.migrations import (
    Migration, QueryStat, SAMPLE_MIGRATIONS, validate_migrations,
    plan_migrations, rollback_plan, recommend_index, index_advice,
    pgvector_index_ddl,
)

def test_sample_migrations_valid():
    report = validate_migrations(SAMPLE_MIGRATIONS)
    assert report.ok and not report.errors

def test_out_of_order_and_duplicate_flagged():
    bad = [Migration(2, "b", "SELECT 1;", "SELECT 1;"),
           Migration(2, "b2", "SELECT 1;", "SELECT 1;"),
           Migration(1, "a", "SELECT 1;", "SELECT 1;")]
    report = validate_migrations(bad)
    assert not report.ok
    assert any("ascending" in e for e in report.errors)
    assert any("duplicate" in e for e in report.errors)

def test_irreversible_warns_and_gap_warns():
    migs = [Migration(1, "a", "SELECT 1;"), Migration(3, "c", "SELECT 1;", "SELECT 1;")]
    report = validate_migrations(migs)
    assert report.ok
    assert any("irreversible" in w for w in report.warnings)
    assert any("gap" in w for w in report.warnings)

def test_destructive_blocked_until_allowed():
    migs = [Migration(1, "drop_old", "DROP TABLE old_docs;", "SELECT 1;")]
    assert not validate_migrations(migs).ok
    assert validate_migrations(migs, allow_destructive=True).ok

def test_plan_skips_applied_and_caps_target():
    plan = plan_migrations(SAMPLE_MIGRATIONS, applied_versions={1}, target_version=2)
    assert plan["pending"] == [(2, "add_kb_embedding")] and plan["steps"] == 1

def test_plan_rejects_unknown_applied():
    with pytest.raises(ValueError):
        plan_migrations(SAMPLE_MIGRATIONS, applied_versions={99})

def test_rollback_newest_first():
    plan = rollback_plan(SAMPLE_MIGRATIONS, applied_versions={1, 2, 3}, to_version=1)
    assert [s[0] for s in plan["steps"]] == [3, 2]

def test_rollback_irreversible_raises():
    migs = [Migration(1, "a", "SELECT 1;", "SELECT 1;"), Migration(2, "b", "SELECT 1;")]
    with pytest.raises(ValueError):
        rollback_plan(migs, applied_versions={1, 2}, to_version=1)

def test_index_recommended_for_hot_selective_column():
    stat = QueryStat("kb_docs", "title", seq_scans=5000, row_estimate=200000, distinct_values=150000)
    ddl = recommend_index(stat)
    assert ddl == "CREATE INDEX CONCURRENTLY idx_kb_docs_title ON kb_docs (title);"

def test_index_skipped_when_cold_small_or_unselective():
    cold = QueryStat("kb_docs", "title", seq_scans=3, row_estimate=200000, distinct_values=150000)
    small = QueryStat("kb_docs", "title", seq_scans=5000, row_estimate=100, distinct_values=90)
    flat = QueryStat("kb_docs", "status", seq_scans=5000, row_estimate=200000, distinct_values=3)
    for stat in (cold, small, flat):
        assert recommend_index(stat) is None
        assert index_advice(stat)["reason"]

def test_pgvector_hnsw_ddl_and_validation():
    ddl = pgvector_index_ddl("kb_docs", "embedding", 1536)
    assert "USING hnsw (embedding vector_cosine_ops)" in ddl
    with pytest.raises(ValueError):
        pgvector_index_ddl("kb_docs", "embedding", 1536, metric="manhattan")
    with pytest.raises(ValueError):
        pgvector_index_ddl("kb_docs", "embedding", 0)
