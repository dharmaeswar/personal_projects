"""Databricks platform administration — the platform-engineering surface.

Mirrors the Greystar Data Platform Engineer JD: Unity Catalog governance,
cluster-policy enforcement, Delta table lifecycle, DBU cost governance,
environment parity across dev/staging/prod, AI-driven observability, and
disaster-recovery readiness. Everything runs locally against declarative
config (dicts), so every check is reproducible with no Databricks workspace,
no Azure subscription, and no credentials. Each function names the
Databricks/Azure operation it mirrors in its docstring.
"""
import math
import statistics

MEDALLION_LAYERS = ("bronze", "silver", "gold")
PRIVILEGES = ("SELECT", "MODIFY", "CREATE TABLE", "USE CATALOG", "USE SCHEMA")


class Governance:
    """Unity Catalog registry: catalogs, schemas, tables, principals, grants.

    Mirrors Unity Catalog metastore objects — catalogs contain schemas,
    schemas contain tables, and grants attach privileges to principals
    (users, groups, service principals). `can_access` answers the same
    question a `SHOW GRANTS` / permission check answers on Databricks.
    """

    def __init__(self):
        self.catalogs = {}   # name -> {"owner": str, "schemas": {name: {"tables": {name: {...}}}}}
        self.principals = {}  # name -> {"type": "user"|"group"|"service_principal", "groups": set}
        self.grants = []      # {"principal": str, "object": str, "privilege": str}

    def add_catalog(self, name, owner):
        if name in self.catalogs:
            raise ValueError(f"catalog {name!r} already exists")
        self.catalogs[name] = {"owner": owner, "schemas": {}}

    def add_schema(self, catalog, schema):
        if catalog not in self.catalogs:
            raise ValueError(f"unknown catalog {catalog!r}")
        schemas = self.catalogs[catalog]["schemas"]
        if schema in schemas:
            raise ValueError(f"schema {schema!r} already exists in {catalog!r}")
        schemas[schema] = {"tables": {}}

    def add_table(self, catalog, schema, table, layer, owner):
        if layer not in MEDALLION_LAYERS:
            raise ValueError(f"layer must be one of {MEDALLION_LAYERS}, got {layer!r}")
        try:
            schemas = self.catalogs[catalog]["schemas"]
        except KeyError:
            raise ValueError(f"unknown catalog {catalog!r}")
        if schema not in schemas:
            raise ValueError(f"unknown schema {schema!r} in {catalog!r}")
        tables = schemas[schema]["tables"]
        if table in tables:
            raise ValueError(f"table {table!r} already exists")
        tables[table] = {"layer": layer, "owner": owner,
                         "path": f"{catalog}.{schema}.{table}"}

    def add_principal(self, name, kind, groups=()):
        if kind not in ("user", "group", "service_principal"):
            raise ValueError(f"unknown principal kind {kind!r}")
        self.principals[name] = {"type": kind, "groups": set(groups)}

    def grant(self, principal, object_path, privilege):
        if principal not in self.principals:
            raise ValueError(f"unknown principal {principal!r}")
        if privilege not in PRIVILEGES:
            raise ValueError(f"unknown privilege {privilege!r}")
        self.grants.append({"principal": principal, "object": object_path,
                            "privilege": privilege})

    def _effective_principals(self, principal):
        """A principal plus every group it belongs to (group grants apply)."""
        info = self.principals.get(principal)
        if info is None:
            return set()
        return {principal} | set(info["groups"])

    def can_access(self, principal, object_path, privilege):
        """True when the principal (or one of its groups) holds the grant."""
        allowed = self._effective_principals(principal)
        return any(g["principal"] in allowed and g["object"] == object_path
                   and g["privilege"] == privilege for g in self.grants)

    def lineage(self, catalog, schema, table):
        """Medallion lineage for a table: gold <- silver <- bronze sources."""
        tables = self.catalogs[catalog]["schemas"][schema]["tables"]
        if table not in tables:
            raise ValueError(f"unknown table {table!r}")
        layer = tables[table]["layer"]
        idx = MEDALLION_LAYERS.index(layer)
        upstream = [t for t, info in tables.items()
                    if MEDALLION_LAYERS.index(info["layer"]) < idx]
        return {"table": tables[table]["path"], "layer": layer,
                "upstream_tables": sorted(upstream)}


def validate_cluster_policy(config, policy):
    """Check a cluster config against a Databricks cluster policy.

    Mirrors the cluster-policy enforcement a workspace admin applies:
    allowed node types, worker caps, auto-termination ceiling, and a
    pinned Spark version prefix. Returns the list of violations (empty
    means the config complies).
    """
    violations = []
    node_type = config.get("node_type_id")
    allowed_types = policy.get("allowed_node_types")
    if allowed_types and node_type not in allowed_types:
        violations.append(f"node_type_id {node_type!r} is not in the allowed list")
    max_workers = policy.get("max_workers")
    workers = config.get("num_workers")
    if max_workers is not None and workers is not None and workers > max_workers:
        violations.append(f"num_workers {workers} exceeds policy max {max_workers}")
    max_idle = policy.get("max_autotermination_minutes")
    idle = config.get("autotermination_minutes")
    if max_idle is not None and idle is not None and idle > max_idle:
        violations.append(
            f"autotermination_minutes {idle} exceeds policy max {max_idle}")
    prefix = policy.get("spark_version_prefix")
    version = config.get("spark_version", "")
    if prefix and not version.startswith(prefix):
        violations.append(
            f"spark_version {version!r} does not start with {prefix!r}")
    if policy.get("require_single_user") and config.get("data_security_mode") != "SINGLE_USER":
        violations.append("data_security_mode must be SINGLE_USER under this policy")
    return violations


def delta_maintenance(tables):
    """Decide Delta maintenance actions per table.

    Mirrors the OPTIMIZE / ZORDER / VACUUM schedule a platform engineer
    runs: tables over the file-count threshold get OPTIMIZE, tables with a
    declared ZORDER column get ZORDER, and tables past the retention window
    get VACUUM. Returns one action dict per table.
    """
    actions = []
    for table in tables:
        name = table["name"]
        files = table.get("file_count", 0)
        days_since_optimize = table.get("days_since_optimize", 0)
        days_since_vacuum = table.get("days_since_vacuum", 0)
        if days_since_vacuum >= table.get("vacuum_retention_days", 30):
            action = "VACUUM"
        elif files >= table.get("optimize_file_threshold", 100) or days_since_optimize >= 7:
            action = "OPTIMIZE"
            if table.get("zorder_by"):
                action = "OPTIMIZE ZORDER BY " + table["zorder_by"]
        else:
            action = "OK"
        actions.append({"table": name, "action": action,
                        "file_count": files,
                        "days_since_optimize": days_since_optimize})
    return actions


def dbu_cost(runs, rate_per_dbu, budget=None):
    """Price Databricks usage from job-run records and flag budget risk.

    Mirrors Databricks DBU billing: cost = duration_hours * dbu_rate *
    cluster_size, summed per job. `runs` are dicts with job name,
    duration in minutes, and DBUs consumed per hour. Returns the total,
    per-job costs, the top spender, and whether the budget is breached.
    """
    per_job = {}
    for run in runs:
        hours = run["duration_minutes"] / 60.0
        cost = round(hours * run["dbus_per_hour"] * rate_per_dbu, 2)
        per_job[run["job"]] = round(per_job.get(run["job"], 0.0) + cost, 2)
    total = round(sum(per_job.values()), 2)
    top = max(per_job.items(), key=lambda kv: kv[1]) if per_job else (None, 0.0)
    return {"per_job": per_job, "total": total,
            "top_spender": {"job": top[0], "cost": top[1]},
            "budget": budget,
            "over_budget": budget is not None and total > budget}


def env_parity(envs):
    """Detect configuration drift across dev / staging / prod workspaces.

    Mirrors environment-parity checks a platform engineer runs before a
    promotion: the same cluster-policy version, Spark version, Unity
    Catalog name, and secret scope must hold in every environment.
    Returns one drift record per (environment, key) that differs from prod.
    """
    keys = ("cluster_policy_version", "spark_version", "catalog",
            "secret_scope", "databricks_runtime")
    prod = envs.get("prod", {})
    drifts = []
    for env, config in sorted(envs.items()):
        if env == "prod":
            continue
        for key in keys:
            if key in prod and config.get(key) != prod[key]:
                drifts.append({"environment": env, "key": key,
                               "value": config.get(key),
                               "prod_value": prod[key]})
    return drifts


def detect_anomalies(durations, threshold_std=2.0):
    """Flag anomalous pipeline runs from their durations (minutes).

    Mirrors AI-driven platform observability: a run whose duration is
    more than `threshold_std` standard deviations above the mean is an
    anomaly worth an incident summary. Needs at least 3 samples; returns
    the mean, stddev, and the anomalous run indices with z-scores.
    """
    if len(durations) < 3:
        return {"mean": None, "std": None, "anomalies": []}
    mean = statistics.fmean(durations)
    std = statistics.pstdev(durations)
    anomalies = []
    if std > 0:
        for i, value in enumerate(durations):
            z = (value - mean) / std
            if z > threshold_std:
                anomalies.append({"run_index": i, "duration_minutes": value,
                                  "z_score": round(z, 2)})
    return {"mean": round(mean, 2), "std": round(std, 2), "anomalies": anomalies}


def sla_risk(durations, sla_minutes):
    """Predict SLA risk from the recent duration trend.

    Fits a least-squares slope over the run durations; if durations are
    rising and the trend line crosses the SLA within the next 3 runs,
    the pipeline is at risk. Returns the slope, the projected next-run
    duration, and the risk flag.
    """
    n = len(durations)
    if n < 3:
        return {"slope": None, "projected_next_minutes": None, "at_risk": False}
    xs = list(range(n))
    mean_x = statistics.fmean(xs)
    mean_y = statistics.fmean(durations)
    denom = sum((x - mean_x) ** 2 for x in xs)
    slope = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, durations)) / denom
    projected = mean_y + slope * (n - mean_x)
    at_risk = slope > 0 and projected >= sla_minutes * 0.9
    return {"slope": round(slope, 3),
            "projected_next_minutes": round(projected, 2),
            "at_risk": at_risk}


def dr_readiness(config):
    """Check disaster-recovery readiness for the data platform.

    Mirrors the DR checklist: RTO/RPO targets defined, ADLS geo-redundant
    storage on, a recovery runbook present, and the last recovery test
    within the 90-day window. Returns one check record per item.
    """
    checks = [
        {"item": "rto_defined", "passed": bool(config.get("rto_minutes")),
         "detail": f"RTO {config.get('rto_minutes')} minutes"},
        {"item": "rpo_defined", "passed": bool(config.get("rpo_minutes")),
         "detail": f"RPO {config.get('rpo_minutes')} minutes"},
        {"item": "geo_redundant_storage",
         "passed": config.get("storage_replication") in ("GRS", "GZRS"),
         "detail": f"replication {config.get('storage_replication')}"},
        {"item": "recovery_runbook",
         "passed": bool(config.get("runbook_path")),
         "detail": f"runbook {config.get('runbook_path') or 'missing'}"},
        {"item": "recovery_tested_recently",
         "passed": (config.get("days_since_recovery_test") is not None
                    and config["days_since_recovery_test"] <= 90),
         "detail": f"last test {config.get('days_since_recovery_test')} days ago"},
    ]
    return {"checks": checks,
            "ready": all(c["passed"] for c in checks)}
