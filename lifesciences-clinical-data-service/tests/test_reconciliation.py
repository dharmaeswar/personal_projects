"""Tests for Python-vs-SQL reconciliation and report exports."""

import csv
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from clinical_service import store as store_mod  # noqa: E402
from clinical_service.reports import export_reports, reconcile  # noqa: E402
from clinical_service.validation import quarantine, validate_lab_row  # noqa: E402


@pytest.fixture()
def conn():
    c = store_mod.connect(":memory:")
    store_mod.seed(c)
    for _, row in store_mod.PLANTED_BAD_ROWS:
        ok, caught = validate_lab_row(dict(row), c)
        assert not ok
        quarantine(c, "seed", caught, row)
    yield c
    c.close()


def test_reconciliation_zero_mismatches(conn):
    assert reconcile(conn) == []


def test_lab_means_inside_seeded_ranges(conn):
    for study_id, _, _ in store_mod.STUDIES:
        means = store_mod.lab_means_sql(conn, study_id)
        for code, (mean, _) in means.items():
            lo, hi = store_mod.LAB_RANGES[code]
            assert lo <= mean <= hi, (study_id, code, mean)


def test_exports(conn, tmp_path):
    summary = export_reports(conn, str(tmp_path))
    assert os.path.exists(summary)
    for study in ("st-101", "st-102", "st-103"):
        path = tmp_path / f"{study}_lab_summary.csv"
        assert path.exists()
        with open(path) as f:
            rows = list(csv.DictReader(f))
        assert len(rows) == 3
        assert all(int(r["n"]) == 80 for r in rows)
    text = open(summary).read()
    assert "lab_results: 720" in text
    assert "quarantine: 6" in text
    assert "reconciliation mismatches: 0" in text


def test_summary_counts(conn, tmp_path):
    export_reports(conn, str(tmp_path))
    text = open(tmp_path / "run_summary.txt").read()
    assert "subjects: 48" in text
    assert "visits: 240" in text
