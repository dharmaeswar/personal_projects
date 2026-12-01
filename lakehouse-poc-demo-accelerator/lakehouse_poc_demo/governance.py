"""Unity Catalog-style governance: registry, masking, grants, lineage.

A small in-memory registry mirroring Unity Catalog concepts — catalogs,
schemas, tables, column masks, grants — plus a lineage log from bronze
to gold to model. No real Databricks workspace is touched.
"""
import json
from pathlib import Path

MASKED = "***MASKED***"


class Catalog:
    """A Unity Catalog-style registry for the demo lakehouse."""

    def __init__(self):
        self.tables = {}   # "catalog.schema.table" -> metadata dict
        self.grants = {}   # "catalog.schema.table" -> {role: [privileges]}
        self.masks = {}    # ("catalog.schema.table", column) -> [roles that see raw]
        self.lineage = []  # {"from": ..., "to": ..., "operation": ...}

    def register(self, name: str, columns: list, owner: str = "solutions-eng"):
        self.tables[name] = {"columns": columns, "owner": owner}

    def grant(self, name: str, role: str, privileges: list):
        self.grants.setdefault(name, {})[role] = privileges

    def mask_column(self, name: str, column: str, visible_to: list):
        """Column mask: only listed roles see the raw value."""
        self.masks[(name, column)] = visible_to

    def add_lineage(self, source: str, target: str, operation: str):
        self.lineage.append({"from": source, "to": target,
                             "operation": operation})

    def read(self, name: str, rows: list, role: str) -> list:
        """Read rows with the role's masks applied.

        Mirrors a Unity Catalog query: masked columns show ***MASKED***
        for roles without access; other columns pass through.
        """
        if name not in self.tables:
            raise KeyError(f"Table not registered: {name}")
        masked_cols = [col for (tbl, col), roles in self.masks.items()
                       if tbl == name and role not in roles]
        out = []
        for row in rows:
            row = dict(row)
            for col in masked_cols:
                if col in row:
                    row[col] = MASKED
            out.append(row)
        return out

    def save(self, out_dir: Path) -> Path:
        path = out_dir / "governance.json"
        path.write_text(json.dumps({
            "tables": self.tables,
            "grants": self.grants,
            "masks": {f"{tbl}::{col}": roles
                      for (tbl, col), roles in self.masks.items()},
            "lineage": self.lineage,
        }, indent=2))
        return path


def build_demo_catalog() -> Catalog:
    """The catalog for the POC demo, with lineage bronze -> gold -> model."""
    cat = Catalog()
    cat.register("demo.retail.bronze_orders",
                 ["order_id", "customer_id", "order_date", "category",
                  "channel", "amount", "ingested_at"])
    cat.register("demo.retail.silver_orders",
                 ["order_id", "customer_id", "order_date", "category",
                  "channel", "amount", "ingested_at"])
    cat.register("demo.retail.gold_daily_revenue",
                 ["order_date", "category", "revenue", "orders"])
    cat.register("demo.retail.gold_customer_ltv",
                 ["customer_id", "region", "lifetime_value", "orders"])
    cat.register("demo.retail.bronze_customers",
                 ["customer_id", "email", "region", "signup_date", "segment"])
    cat.grant("demo.retail.bronze_customers", "analyst", ["SELECT"])
    cat.grant("demo.retail.bronze_customers", "admin", ["SELECT", "MODIFY"])
    cat.grant("demo.retail.gold_daily_revenue", "analyst", ["SELECT"])
    cat.mask_column("demo.retail.bronze_customers", "email",
                    visible_to=["admin"])
    cat.add_lineage("demo.retail.bronze_orders", "demo.retail.silver_orders",
                    "MERGE + quarantine")
    cat.add_lineage("demo.retail.silver_orders", "demo.retail.gold_daily_revenue",
                    "aggregate")
    cat.add_lineage("demo.retail.silver_orders", "demo.retail.gold_customer_ltv",
                    "aggregate")
    cat.add_lineage("demo.retail.gold_customer_ltv", "demo.ml.churn_model",
                    "feature input")
    return cat
