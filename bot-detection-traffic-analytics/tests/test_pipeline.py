"""End-to-end pipeline tests."""

import json
import os
import sqlite3

from botdetect import pipeline

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(HERE)


def test_generate_accounts_mix_and_labels():
    records = pipeline.generate_accounts(seed=42, n=500)
    assert len(records) == 500
    segments = {r["segment"] for r in records}
    assert segments == {"human", "scraper", "fake_account", "metric_inflation",
                        "legit_automation"}
    assert all(r["account_id"].startswith("acct-") for r in records)


def test_generate_accounts_is_deterministic():
    first = pipeline.generate_accounts(seed=7, n=50)
    second = pipeline.generate_accounts(seed=7, n=50)
    assert first == second


def test_run_report_shape():
    report, _ = pipeline.run(seed=42, n=500)
    assert report["n_accounts"] == 500
    assert report["n_train"] == 300
    assert report["n_test"] == 200
    assert len(report["decisions"]) == 200
    ev = report["evaluation"]
    for key in ("precision", "recall", "f1", "roc_auc", "false_positive_rate"):
        assert 0.0 <= ev[key] <= 1.0
    assert ev["confusion_matrix"]["tp"] + ev["confusion_matrix"]["fn"] > 0


def test_run_finds_coordinated_clusters():
    report, _ = pipeline.run(seed=42, n=500)
    assert report["n_clusters_found"] > 0
    assert len(report["flagged_clusters"]) > 0


def test_run_beats_chance_on_test_set():
    report, _ = pipeline.run(seed=42, n=500)
    ev = report["evaluation"]
    assert ev["roc_auc"] > 0.8
    assert ev["f1"] > 0.6


def test_legit_automation_mostly_not_flagged():
    report, _ = pipeline.run(seed=42, n=500)
    watch = report["false_positive_watch"]
    assert watch["legit_automation_total"] > 0
    flagged_rate = watch["legit_automation_flagged"] / watch["legit_automation_total"]
    assert flagged_rate < 0.5  # velocity alone must not condemn CI/crawlers


def test_store_results_writes_sqlite(tmp_path):
    report, records = pipeline.run(seed=42, n=100)
    db_path = str(tmp_path / "test.db")
    pipeline.store_results(db_path, records, report)
    conn = sqlite3.connect(db_path)
    count = conn.execute("SELECT COUNT(*) FROM account_scores").fetchone()[0]
    conn.close()
    assert count == len(report["decisions"])


def test_dashboard_text_covers_key_sections():
    report, _ = pipeline.run(seed=42, n=200)
    text = pipeline.dashboard_text(report)
    assert "BOT DETECTION" in text
    assert "precision" in text
    assert "Per-segment F1" in text
    assert "Threshold sweep" in text
    assert "Coordinated clusters" in text
