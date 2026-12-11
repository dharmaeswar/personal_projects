from research_assistant.corpus import CORPUS
from research_assistant.pipeline import (
    corpus_scorecard, holdout_gap, ingest_records, reliability_monitor,
    reproducibility_check,
)

LONG = " ".join(["research"] * 30)


def rec(doc_id="D1", company="Acme", doc_type="analyst_note",
        date="2026-11-01", text=LONG):
    return {"doc_id": doc_id, "company": company, "doc_type": doc_type,
            "date": date, "text": text}


def test_ingest_accepts_valid_and_fingerprints():
    out = ingest_records([rec(), rec("D2", text=LONG + " more")])
    assert len(out.accepted) == 2 and out.acceptance_rate == 1.0
    assert all(len(r["fingerprint"]) == 64 for r in out.accepted)


def test_ingest_rejects_missing_bad_date_and_short():
    out = ingest_records([rec("A", company=""), rec("B", date="Nov 1"),
                          rec("C", text="too short")])
    assert len(out.accepted) == 0 and len(out.rejected) == 3


def test_ingest_dedupes_identical_content():
    out = ingest_records([rec(), rec()])
    assert len(out.accepted) == 1 and out.duplicates == ["D1"]


def test_scorecard_coverage_stale_and_bias():
    rows = ingest_records([rec("A", date="2025-01-01"),
                           rec("B", text=LONG + " x"),
                           rec("C", company="Beacon", text=LONG + " y")]).accepted
    card = corpus_scorecard(rows, as_of="2026-12-11", stale_days=180)
    assert card["documents"] == 3 and card["companies"] == 2
    assert card["stale_documents"] == ["A"]
    assert card["coverage_bias_flag"] is True  # Acme is 2/3 of corpus


def test_scorecard_on_seeded_corpus():
    rows = ingest_records([vars(d) for d in CORPUS]).accepted
    card = corpus_scorecard(rows, as_of="2026-12-11")
    assert card["documents"] == len(CORPUS) and card["companies"] >= 4


def test_reliability_monitor_alerts():
    runs = [{"query_id": "q1", "latency_ms": 100, "groundedness": 1.0,
             "guardrail_pass": True},
            {"query_id": "q2", "latency_ms": 5000, "groundedness": 0.5,
             "guardrail_pass": False}]
    mon = reliability_monitor(runs)
    assert mon["healthy"] is False and len(mon["alerts"]) == 3
    assert reliability_monitor(runs[:1])["healthy"] is True


def test_reproducibility_and_holdout_gap():
    chk = reproducibility_check(lambda x: {"v": x * 2}, [1, 2, 3])
    assert chk["reproducible"] is True and len(chk["output_digest"]) == 16
    assert holdout_gap(0.95, 0.60)["overfit_flag"] is True
    assert holdout_gap(0.90, 0.85)["overfit_flag"] is False
