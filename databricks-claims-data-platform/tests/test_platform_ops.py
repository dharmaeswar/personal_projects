"""Tests for Databricks platform administration (platform_ops)."""
import pytest

from claims_platform.platform_ops import (
    Governance, delta_maintenance, detect_anomalies, dbu_cost, dr_readiness,
    env_parity, sla_risk, validate_cluster_policy,
)


def _gov():
    gov = Governance()
    gov.add_catalog("claims", owner="data-platform")
    gov.add_schema("claims", "raw")
    gov.add_schema("claims", "curated")
    gov.add_table("claims", "raw", "claims_bronze", "bronze", owner="ingest-sp")
    gov.add_table("claims", "curated", "claims_silver", "silver", owner="ingest-sp")
    gov.add_table("claims", "curated", "claims_gold", "gold", owner="ingest-sp")
    gov.add_principal("analyst-alex", "user", groups=["analysts"])
    gov.add_principal("analysts", "group")
    gov.add_principal("ingest-sp", "service_principal")
    return gov


def test_governance_tables_register_with_medallion_layers():
    gov = _gov()
    table = gov.catalogs["claims"]["schemas"]["curated"]["tables"]["claims_gold"]
    assert table["layer"] == "gold"
    assert table["path"] == "claims.curated.claims_gold"


def test_governance_rejects_bad_layer():
    gov = _gov()
    with pytest.raises(ValueError, match="layer"):
        gov.add_table("claims", "raw", "bad", "platinum", owner="x")


def test_governance_rejects_unknown_catalog_and_duplicate_table():
    gov = _gov()
    with pytest.raises(ValueError, match="unknown catalog"):
        gov.add_schema("nope", "s")
    with pytest.raises(ValueError, match="already exists"):
        gov.add_table("claims", "raw", "claims_bronze", "bronze", owner="x")


def test_grant_and_direct_access():
    gov = _gov()
    gov.grant("ingest-sp", "claims.raw.claims_bronze", "MODIFY")
    assert gov.can_access("ingest-sp", "claims.raw.claims_bronze", "MODIFY")
    assert not gov.can_access("ingest-sp", "claims.raw.claims_bronze", "SELECT")
    assert not gov.can_access("analyst-alex", "claims.raw.claims_bronze", "MODIFY")


def test_group_grant_flows_to_members():
    gov = _gov()
    gov.grant("analysts", "claims.curated.claims_gold", "SELECT")
    assert gov.can_access("analyst-alex", "claims.curated.claims_gold", "SELECT")
    assert not gov.can_access("ingest-sp", "claims.curated.claims_gold", "SELECT")


def test_grant_rejects_unknown_principal_and_privilege():
    gov = _gov()
    with pytest.raises(ValueError, match="unknown principal"):
        gov.grant("ghost", "claims.raw.claims_bronze", "SELECT")
    with pytest.raises(ValueError, match="unknown privilege"):
        gov.grant("ingest-sp", "claims.raw.claims_bronze", "DROP")


def test_lineage_lists_upstream_tables():
    gov = _gov()
    lineage = gov.lineage("claims", "curated", "claims_gold")
    assert lineage["layer"] == "gold"
    # Only tables in the same schema are listed; bronze lives in "raw".
    assert lineage["upstream_tables"] == ["claims_silver"]
    bronze = gov.lineage("claims", "raw", "claims_bronze")
    assert bronze["upstream_tables"] == []


POLICY = {"allowed_node_types": ["Standard_DS3_v2", "Standard_DS4_v2"],
          "max_workers": 8, "max_autotermination_minutes": 60,
          "spark_version_prefix": "14.3", "require_single_user": True}

GOOD_CLUSTER = {"node_type_id": "Standard_DS3_v2", "num_workers": 4,
                "autotermination_minutes": 30, "spark_version": "14.3.x-gpu-ml-scala2.12",
                "data_security_mode": "SINGLE_USER"}


def test_cluster_policy_clean_config_passes():
    assert validate_cluster_policy(GOOD_CLUSTER, POLICY) == []


def test_cluster_policy_reports_each_violation():
    bad = dict(GOOD_CLUSTER, node_type_id="Standard_F16", num_workers=12,
               autotermination_minutes=120, spark_version="13.0.x",
               data_security_mode="USER_ISOLATION")
    violations = validate_cluster_policy(bad, POLICY)
    assert len(violations) == 5
    assert any("node_type_id" in v for v in violations)
    assert any("num_workers 12" in v for v in violations)
    assert any("autotermination" in v for v in violations)
    assert any("spark_version" in v for v in violations)
    assert any("SINGLE_USER" in v for v in violations)


def test_cluster_policy_missing_keys_do_not_crash():
    assert validate_cluster_policy({}, {}) == []


def test_delta_maintenance_vacuum_beats_optimize():
    tables = [{"name": "claims_silver", "file_count": 500,
               "days_since_optimize": 10, "days_since_vacuum": 45,
               "vacuum_retention_days": 30, "zorder_by": "service_date"}]
    actions = delta_maintenance(tables)
    assert actions[0]["action"] == "VACUUM"


def test_delta_maintenance_zorder_and_ok():
    tables = [{"name": "claims_gold", "file_count": 250,
               "days_since_optimize": 2, "days_since_vacuum": 5,
               "zorder_by": "service_date"},
              {"name": "claims_bronze", "file_count": 12,
               "days_since_optimize": 1, "days_since_vacuum": 2}]
    actions = delta_maintenance(tables)
    assert actions[0]["action"] == "OPTIMIZE ZORDER BY service_date"
    assert actions[1]["action"] == "OK"


def test_dbu_cost_totals_and_top_spender():
    runs = [{"job": "claims_daily", "duration_minutes": 60, "dbus_per_hour": 10},
            {"job": "claims_daily", "duration_minutes": 30, "dbus_per_hour": 10},
            {"job": "score_ml", "duration_minutes": 120, "dbus_per_hour": 4}]
    result = dbu_cost(runs, rate_per_dbu=0.55, budget=10.0)
    assert result["per_job"] == {"claims_daily": 8.25, "score_ml": 4.4}
    assert result["total"] == 12.65
    assert result["top_spender"] == {"job": "claims_daily", "cost": 8.25}
    assert result["over_budget"] is True


def test_dbu_cost_empty_and_no_budget():
    result = dbu_cost([], rate_per_dbu=0.55)
    assert result["total"] == 0.0
    assert result["top_spender"] == {"job": None, "cost": 0.0}
    assert result["over_budget"] is False


def test_env_parity_flags_drift_vs_prod():
    envs = {"dev": {"cluster_policy_version": "v3", "spark_version": "14.3.x",
                    "catalog": "claims", "secret_scope": "claims-kv",
                    "databricks_runtime": "14.3"},
            "staging": {"cluster_policy_version": "v2", "spark_version": "14.3.x",
                        "catalog": "claims", "secret_scope": "claims-kv",
                        "databricks_runtime": "14.3"},
            "prod": {"cluster_policy_version": "v3", "spark_version": "14.3.x",
                     "catalog": "claims", "secret_scope": "claims-kv",
                     "databricks_runtime": "14.3"}}
    drifts = env_parity(envs)
    assert drifts == [{"environment": "staging", "key": "cluster_policy_version",
                       "value": "v2", "prod_value": "v3"}]


def test_env_parity_clean_when_all_match():
    envs = {"dev": {"spark_version": "14.3.x"}, "prod": {"spark_version": "14.3.x"}}
    assert env_parity(envs) == []


def test_detect_anomalies_flags_outlier_run():
    durations = [42, 44, 41, 43, 45, 42, 180]
    result = detect_anomalies(durations)
    assert len(result["anomalies"]) == 1
    assert result["anomalies"][0]["run_index"] == 6
    assert result["anomalies"][0]["duration_minutes"] == 180
    assert result["anomalies"][0]["z_score"] > 2.0


def test_detect_anomalies_needs_three_samples_and_handles_flat_series():
    assert detect_anomalies([10, 20])["anomalies"] == []
    assert detect_anomalies([50, 50, 50, 50])["anomalies"] == []


def test_sla_risk_rising_trend_is_at_risk():
    result = sla_risk([40, 45, 50, 55, 60], sla_minutes=70)
    assert result["slope"] > 0
    assert result["at_risk"] is True
    assert result["projected_next_minutes"] >= 63.0


def test_sla_risk_flat_series_is_safe_and_short_series_unknown():
    assert sla_risk([40, 40, 40, 40], sla_minutes=70)["at_risk"] is False
    short = sla_risk([40, 45], sla_minutes=70)
    assert short["slope"] is None and short["at_risk"] is False


def test_dr_readiness_all_checks_pass():
    config = {"rto_minutes": 120, "rpo_minutes": 15,
              "storage_replication": "GRS",
              "runbook_path": "runbooks/dr-workspace-recovery.md",
              "days_since_recovery_test": 30}
    result = dr_readiness(config)
    assert result["ready"] is True
    assert all(c["passed"] for c in result["checks"])


def test_dr_readiness_lists_each_gap():
    config = {"rto_minutes": None, "rpo_minutes": 15,
              "storage_replication": "LRS", "runbook_path": "",
              "days_since_recovery_test": 200}
    result = dr_readiness(config)
    assert result["ready"] is False
    failed = [c["item"] for c in result["checks"] if not c["passed"]]
    assert failed == ["rto_defined", "geo_redundant_storage",
                      "recovery_runbook", "recovery_tested_recently"]
