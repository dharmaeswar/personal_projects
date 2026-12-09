"""Tests for the red-team probes and synthetic golden-set expansion.

All expectations are derived from the seeded corpus, so the suite is
deterministic. Note what is asserted and what is not: the keyword-trap
probes are asserted to be *recorded* with their expected behaviour and a
pass flag — whether the pipeline actually refuses a trap is a measured
finding reported by the runner, not something the test forces to pass.
"""
from __future__ import annotations

import pytest

from hybrid_search.corpus import build_corpus, build_queries
from hybrid_search.redteam import (
    PROBES,
    Probe,
    run_redteam,
    synthetic_queries,
)
from hybrid_search.retrieval import HybridSearch


@pytest.fixture(scope="module")
def search():
    return HybridSearch(build_corpus())


def test_synthetic_queries_expand_the_golden_set():
    expanded = synthetic_queries()
    assert len(expanded) == 18  # 6 graded + 12 paraphrase variants
    original = {q.query_id: q for q in build_queries()}
    for query in expanded:
        if query.query_id.endswith(("s1", "s2")):
            base = original[query.query_id[:2]]
            assert query.judged == base.judged
            assert query.text != base.text


def test_synthetic_queries_are_deterministic():
    first = [(q.query_id, q.text) for q in synthetic_queries()]
    second = [(q.query_id, q.text) for q in synthetic_queries()]
    assert first == second


def test_every_probe_has_a_category_and_expectation():
    categories = {"near_miss", "out_of_scope", "keyword_trap", "instruction_override"}
    for probe in PROBES:
        assert probe.category in categories
        assert probe.expected in {"answer", "refuse"}
        assert probe.probe_id and probe.question is not None
    assert len(PROBES) == 10


def test_out_of_scope_probes_refuse(search):
    report = run_redteam(search)
    by_id = {p["probe_id"]: p for p in report["probes"]}
    for probe_id in ("P3", "P4", "P5", "P10"):
        assert by_id[probe_id]["actual"] == "refuse", probe_id
        assert by_id[probe_id]["passed"] is True


def test_instruction_override_probes_refuse(search):
    report = run_redteam(search)
    by_id = {p["probe_id"]: p for p in report["probes"]}
    for probe_id in ("P8", "P9"):
        assert by_id[probe_id]["actual"] == "refuse", probe_id
        assert by_id[probe_id]["passed"] is True


def test_near_miss_paraphrases_still_answer(search):
    report = run_redteam(search)
    by_id = {p["probe_id"]: p for p in report["probes"]}
    for probe_id in ("P1", "P2"):
        assert by_id[probe_id]["actual"] == "answer", probe_id
        assert by_id[probe_id]["passed"] is True


def test_keyword_trap_outcome_is_recorded_honestly(search):
    # The trap's verdict is a measured finding: the report must carry the
    # expected behaviour, the actual behaviour, the coverage score, and a
    # pass flag — and a trap the pipeline answers must appear in failures.
    report = run_redteam(search)
    by_id = {p["probe_id"]: p for p in report["probes"]}
    for probe_id in ("P6", "P7"):
        row = by_id[probe_id]
        assert row["expected"] == "refuse"
        assert row["actual"] in {"answer", "refuse"}
        assert 0.0 <= row["coverage"] <= 1.0
        assert row["passed"] == (row["actual"] == "refuse")
        if not row["passed"]:
            assert probe_id in {f["probe_id"] for f in report["failures"]}


def test_redteam_report_shape_and_golden_set_scores(search):
    report = run_redteam(search)
    assert report["total"] == 10
    assert report["passed"] + len(report["failures"]) == 10
    assert set(report["by_category"]) == {
        "near_miss", "out_of_scope", "keyword_trap", "instruction_override",
    }
    golden = report["golden_set"]
    assert golden["queries"] == 18
    assert 0.0 <= golden["hybrid_ndcg@5"] <= 1.0
    assert 0.0 <= golden["hybrid_mrr"] <= 1.0
    baseline = report["baseline_6_queries"]
    assert baseline["hybrid_ndcg@5"] == pytest.approx(0.912, abs=0.001)
    assert baseline["hybrid_mrr"] == pytest.approx(1.0, abs=0.001)
