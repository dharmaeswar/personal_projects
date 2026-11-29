import ast
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from run_pipeline import run  # noqa: E402
from shipment_stream.events import generate_events  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def test_end_to_end_run_loads_rows_and_reports():
    summary = run(n_events=200, seed=42, verbose=False)
    # 200 generated + 1 duplicate + 1 late = 202 published.
    assert summary["published"] == 202
    # Duplicate removed, late quarantined -> 200 loaded.
    assert summary["loaded_rows"] == 200
    assert summary["duplicates"] == 1
    assert summary["late"] == 1
    assert summary["checks_passed"] == summary["checks_total"] == 6
    assert summary["quality_failed_rows"] == 0
    assert summary["shipments_tracked"] == len(
        {e["shipment_id"] for e in generate_events(200, seed=42)[:200]}
    )
    assert summary["dlq_size"] == 0
    assert summary["completeness_pct"] == 100.0


def test_end_to_end_small_run():
    summary = run(n_events=20, seed=3, verbose=False)
    assert summary["loaded_rows"] == 20
    assert summary["checks_passed"] == summary["checks_total"]


def test_dag_file_parses_as_python():
    source = (ROOT / "dags" / "shipment_pipeline_dag.py").read_text()
    tree = ast.parse(source)
    assert any(isinstance(n, ast.With) for n in ast.walk(tree))


def test_terraform_file_present_and_names_core_resources():
    text = (ROOT / "iac" / "main.tf").read_text()
    for token in (
        "google_pubsub_topic",
        "google_bigquery_table",
        "google_dataproc_cluster",
        "google_storage_bucket",
    ):
        assert token in text
