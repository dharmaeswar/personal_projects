"""Tests for versioned tables, masking, MLflow tracking, Genie, lineage."""

import pytest

from fde_lakehouse.data import generate
from fde_lakehouse.lakehouse import Lakehouse
from fde_lakehouse.masking import AccessControl, mask_agent
from fde_lakehouse.mlflow_tracking import Experiment
from fde_lakehouse.genie import answer_question, run_eval
from fde_lakehouse.lineage import Lineage
from fde_lakehouse.transforms import bronze_to_silver, silver_to_gold


def _gold():
    agents, _, commissions, distribution = generate()
    clean, _ = bronze_to_silver(commissions, {a["agent_id"] for a in agents})
    return silver_to_gold(clean, distribution)


def test_versioned_table_write_read_timetravel():
    lh = Lakehouse()
    t = lh.table("bronze", "commissions")
    t.write([{"id": 1}], "ingest", "u", "src")
    t.write([{"id": 1}, {"id": 2}], "append", "u", "src")
    assert len(t.read()) == 2
    assert len(t.read(version=0)) == 1
    assert t.latest_version == 1
    assert [h["op"] for h in t.history()] == ["ingest", "append"]
    with pytest.raises(ValueError):
        t.read(version=5)
    assert lh.list_tables() == ["bronze.commissions"]


def test_masking_hides_pii_for_analyst():
    agents, _, _, _ = generate()
    ac = AccessControl()
    masked = ac.read_agents(agents, "analyst", "dharmaeswar")
    assert masked[0]["email"] == "a***@example.invalid"
    assert masked[0]["last_name"] == "***"
    assert masked[0]["license_no"] == "***-00"
    assert "agent001" not in masked[0]["email"]
    assert ac.audit[0]["access"] == "masked"


def test_admin_clear_read_is_audited():
    agents, _, _, _ = generate()
    ac = AccessControl()
    clear = ac.read_agents(agents, "admin", "dharmaeswar")
    assert clear[0]["email"] == "agent001@example.invalid"
    assert ac.audit[0]["access"] == "CLEAR-PII"
    with pytest.raises(ValueError):
        ac.read_agents(agents, "superuser", "dharmaeswar")


def test_mask_agent_does_not_mutate_input():
    agents, _, _, _ = generate()
    original = dict(agents[0])
    mask_agent(agents[0])
    assert agents[0] == original


def test_experiment_best_run_and_registry():
    exp = Experiment("demo")
    exp.log_run({"a": 1}, {"r2": 0.5})
    best = exp.log_run({"a": 2}, {"r2": 0.8})
    exp.log_run({"a": 3}, {"r2": 0.6})
    assert exp.best_run("r2")["run_id"] == best["run_id"]
    assert exp.best_run("missing") is None
    model = exp.register_model("m", best["run_id"], "test")
    assert model["version"] == 1 and model["stage"] == "None"
    with pytest.raises(ValueError):
        exp.transition_stage("m", 1, "Production", "")
    exp.transition_stage("m", 1, "Production", "best R2")
    assert model["stage"] == "Production"
    with pytest.raises(ValueError):
        exp.transition_stage("m", 9, "Production", "x")


def test_genie_answers_are_grounded():
    gold = _gold()
    for q in ("total commission by month", "total commission by broker",
              "premium attainment by region", "total premium by broker"):
        r = answer_question(q, gold)
        assert r["refused"] is False
        assert r["grounded"] is True
        assert r["sql"] and "gold." in r["sql"]


def test_genie_refuses_unknown_questions():
    gold = _gold()
    r = answer_question("who is the best agent?", gold)
    assert r["refused"] is True
    assert r["grounded"] is False


def test_genie_eval_accuracy():
    gold = _gold()
    out = run_eval(gold)
    assert out["summary"] == {"asked": 4, "answered": 4, "grounded": 4,
                              "accuracy": 1.0}


def test_lineage_trace():
    lin = Lineage()
    lin.record("ingest", "bronze.commissions", "seed", "load", "u", 245, 245)
    lin.record("cleanse", "silver.commissions", "bronze.commissions",
               "dedup", "u", 245, 240)
    assert len(lin.trace("silver.commissions")) == 1
    assert lin.audit_summary() == {"events": 2, "tables": ["bronze.commissions",
                                                           "silver.commissions"]}
