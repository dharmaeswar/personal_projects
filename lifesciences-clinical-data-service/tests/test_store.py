"""Tests for the seeded store: counts, indexes, query-plan checks."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from clinical_service import store as store_mod  # noqa: E402


@pytest.fixture()
def conn():
    c = store_mod.connect(":memory:")
    store_mod.seed(c)
    yield c
    c.close()


def test_seed_counts(conn):
    counts = {
        table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        for table in ("studies", "subjects", "visits", "lab_results")
    }
    assert counts == {"studies": 3, "subjects": 48,
                      "visits": 240, "lab_results": 720}


def test_seed_is_deterministic():
    a = store_mod.connect(":memory:")
    b = store_mod.connect(":memory:")
    store_mod.seed(a)
    store_mod.seed(b)
    rows_a = a.execute("SELECT visit_id, lab_code, value FROM lab_results ORDER BY 1, 2").fetchall()
    rows_b = b.execute("SELECT visit_id, lab_code, value FROM lab_results ORDER BY 1, 2").fetchall()
    assert [tuple(r) for r in rows_a] == [tuple(r) for r in rows_b]


def test_subjects_by_study(conn):
    subjects = store_mod.subjects_by_study(conn, "ST-101")
    assert len(subjects) == 16
    assert all(s["subject_id"].startswith("ST-101-") for s in subjects)


def test_visits_for_subject(conn):
    visits = store_mod.visits_for_subject(conn, "ST-102-S01")
    assert len(visits) == 5
    assert [v["visit_number"] for v in visits] == [1, 2, 3, 4, 5]


def test_labs_for_visit(conn):
    labs = store_mod.labs_for_visit(conn, "V-0001")
    assert [lab["lab_code"] for lab in labs] == ["ALT", "CREAT", "HGB"]
    assert all(0 < lab["value"] for lab in labs)


def test_lab_means_cover_all_codes(conn):
    means = store_mod.lab_means_sql(conn, "ST-103")
    assert set(means) == {"HGB", "ALT", "CREAT"}
    assert all(n == 80 for _, n in means.values())


def test_indexes_exist(conn):
    indexes = {r[1] for r in conn.execute("PRAGMA index_list('lab_results')")}
    assert {"idx_labs_visit", "idx_labs_code"} <= indexes
    indexes = {r[1] for r in conn.execute("PRAGMA index_list('visits')")}
    assert "idx_visits_subject" in indexes


def test_hot_queries_use_indexes(conn):
    assert store_mod.explain_uses_index(
        conn, "SELECT * FROM lab_results WHERE visit_id = ?", ("V-0001",))
    assert store_mod.explain_uses_index(
        conn, "SELECT * FROM lab_results WHERE lab_code = ?", ("HGB",))
    assert store_mod.explain_uses_index(
        conn, "SELECT * FROM visits WHERE subject_id = ?", ("ST-101-S01",))
