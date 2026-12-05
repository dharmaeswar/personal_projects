import json
import threading
import urllib.request

from genai_pipeline import analytics
from genai_pipeline.api import make_handler
from genai_pipeline.pipeline import run_pipeline
from genai_pipeline.report import bar_chart, render_report, summary_table
from genai_pipeline.store import ArtifactStore
from http.server import ThreadingHTTPServer


def test_store_put_get_list(tmp_path):
    store = ArtifactStore(str(tmp_path), bucket="test-bucket")
    store.put_json("s3://test-bucket/runs/a.json", {"n": 1})
    assert json.loads(store.get("s3://test-bucket/runs/a.json")) == {"n": 1}
    assert store.list_keys("runs/") == ["s3://test-bucket/runs/a.json"]


def test_store_rejects_wrong_bucket(tmp_path):
    store = ArtifactStore(str(tmp_path), bucket="test-bucket")
    try:
        store.put("s3://other-bucket/x.txt", "hi")
    except ValueError as exc:
        assert "test-bucket" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_report_renders_tables_and_charts(db_path, mart_rows):
    analysis = analytics.analyze(db_path)
    text = render_report(analysis, [])
    assert "LOSS RATIO BY PRODUCT" in text
    assert "STD" in text and "LTD" in text and "Life" in text
    assert "0/0 explanations grounded" in text
    chart = bar_chart([("STD", 10), ("LTD", 5)])
    assert chart.splitlines()[0].count("#") == 40
    assert chart.splitlines()[1].count("#") == 20
    table = summary_table(analysis["loss_ratio_by_product"])
    assert "Loss ratio" in table


def test_pipeline_end_to_end(tmp_path):
    manifest = run_pipeline(str(tmp_path))
    assert manifest["seeded_rows"] == {"policies": 60, "claims": 180,
                                        "premiums": 720}
    assert manifest["ingested_counts"] == {"policies": 60, "claims": 180,
                                           "premiums": 720}
    assert manifest["quarantined_rows"] == 0
    assert manifest["grounded_explanations"] == 180
    assert manifest["total_explanations"] == 180
    assert (tmp_path / "output" / "analytics_report.txt").exists()
    assert (tmp_path / "output" / "warehouse.db").exists()
    assert (tmp_path / "artifacts" / "genai-analytics-artifacts"
            / "reports" / "analytics_report.json").exists()


def test_api_health_and_claim_summary(tmp_path):
    base = str(tmp_path)
    run_pipeline(base)
    db_path = str(tmp_path / "output" / "warehouse.db")
    store = ArtifactStore(str(tmp_path / "artifacts"),
                          bucket="genai-analytics-artifacts")
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0),
        make_handler(store, db_path, lambda: run_pipeline(base)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/health") as resp:
            assert json.loads(resp.read()) == {"status": "ok"}
        with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/claims/C0001/summary") as resp:
            payload = json.loads(resp.read())
        assert payload["claim_id"] == "C0001"
        assert payload["grounded"] is True
        assert "C0001" in payload["explanation"]
        try:
            urllib.request.urlopen(
                f"http://127.0.0.1:{port}/claims/C9999/summary")
        except urllib.error.HTTPError as exc:
            assert exc.code == 404
        else:
            raise AssertionError("expected 404")
    finally:
        server.shutdown()
        server.server_close()
