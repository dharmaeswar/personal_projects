"""Observability monitors, CI gates, the YAML parser, self-healing."""

from pathlib import Path

from src import ci as ci_mod
from src import contracts, models, observability, run as run_mod
from src import seed, semantic, yaml_lite

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_yaml_lite_parses_configs():
    schema = yaml_lite.load(str(PROJECT_ROOT / "models" / "schema.yml"))
    assert schema["version"] == 2
    assert len(schema["sources"]) == 1
    assert len(schema["sources"][0]["tables"]) == 5
    assert len(schema["models"]) == 7
    metrics = yaml_lite.load(
        str(PROJECT_ROOT / "configs" / "semantic_layer.yaml"))
    assert len(metrics["metrics"]) == 5
    assert metrics["metrics"][0]["name"] == "persistency_rate"


def test_monitors_all_pass(conn, schema):
    monitors = observability.run_monitors(conn, schema, seed.RUN_DATE)
    assert len(monitors) == 5 + 1 + 5  # freshness + volume + drift
    assert all(m["status"] == "PASS" for m in monitors), monitors


def test_contract_completeness_catches_planted_nulls(conn, schema):
    results = contracts.validate_sources(conn, schema, seed.RUN_DATE)
    by_key = {(r["source"], r["check"]): r for r in results}
    assert by_key[("holders", "completeness:dob")]["status"] == "FAIL"
    assert by_key[("holders", "completeness:dob")]["detail"].startswith("2 nulls")
    assert by_key[("premiums", "completeness:policy_id")]["status"] == "FAIL"
    assert by_key[("policies", "freshness")]["status"] == "PASS"


def test_ci_gates_all_pass(conn, schema, tmp_path, monkeypatch):
    # CI checks for a regenerated catalog; point the catalog check at a
    # temp output dir by running it after a full run writes one.
    report = run_mod.main()
    assert report["ci_failed"] == 0
    assert report["tests_failed"] == 5
    assert report["ci_passed"] == len(report["ci_gates"])


def test_self_healing_reloads_stale_month(conn):
    newest = conn.execute(
        "SELECT MAX(premium_month) FROM int_policy_monthly").fetchone()[0]
    conn.execute(
        "DELETE FROM int_policy_monthly WHERE premium_month = ?",
        (newest,))
    conn.commit()
    result = run_mod.check_and_remediate(conn, PROJECT_ROOT)
    assert result["action"] == "re-ran incremental load"
    assert result["detail"].startswith("watermark was")
    restored = conn.execute(
        "SELECT MAX(premium_month) FROM int_policy_monthly").fetchone()[0]
    assert restored == newest
