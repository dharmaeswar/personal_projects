"""Governed semantic layer over the medallion lakehouse.

A semantic layer is the governed set of metric definitions that BI tools,
analysts, and AI workloads query instead of raw tables: one name, one
definition, one owner, with lineage back to the gold table it reads and
the silver table that gold table was built from. It is the layer Nike's
CP&I Data and Analytics Engineering team describes as the cross-capability
data foundation's semantic layer — the same definitions powering Advanced
Analytics, Business Intelligence, and AI solutions.

This runs locally with pandas — no Databricks Unity Catalog, BI server, or
feature store is involved — so every operation names the governed-layer
concept it mirrors:

- metric definition       -> :class:`MetricDefinition` (name, owner, grain,
                               measure, source table, dimensions)
- governed catalog        -> :class:`SemanticLayer` (register once, reject
                               duplicates and unknown measures)
- validation              -> :meth:`SemanticLayer.validate`: every metric's
                               source table and columns must exist before
                               any query runs, the way a semantic model
                               fails validation on a renamed column
- metric query            -> :meth:`SemanticLayer.compute`: the measure is
                               computed from the registered source table
                               only, grouped by the registered dimensions
- generated SQL           -> :meth:`SemanticLayer.metric_sql`: the SQL a BI
                               tool would run for the metric, generated
                               from the definition (not hand-written)
- lineage                 -> :meth:`SemanticLayer.lineage`: metric ->
                               gold table -> silver table, so a wrong
                               number can be traced to its source
- AI-ready features       -> metrics feed the feature pipeline in
                               ``lakehouse.delta.build_features``; the
                               semantic layer is the single place a
                               GenAI / ML workload reads a definition from

All data is synthetic and seeded. Nothing here is a claim about any real
institution.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

MEASURES = ("sum", "mean", "count", "ratio", "share")

# Metric -> gold table -> silver source. Kept explicit so lineage never
# has to be inferred from code.
LINEAGE = {
    "daily_revenue": ["silver_orders"],
    "silver_orders": ["bronze_orders"],
}


@dataclass(frozen=True)
class MetricDefinition:
    """One governed metric: name, owner, grain, measure, source, dims."""

    name: str
    description: str
    owner: str
    grain: str
    source_table: str
    measure: str
    measure_column: str | None = None
    numerator_column: str | None = None
    denominator_column: str | None = None
    dimensions: tuple[str, ...] = ()
    upstream: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.measure not in MEASURES:
            raise ValueError(
                f"unknown measure {self.measure!r}; expected one of {MEASURES}"
            )
        if self.measure in ("sum", "mean", "count") and not self.measure_column:
            raise ValueError(f"measure {self.measure!r} needs a measure_column")
        if self.measure in ("ratio", "share") and not (
            self.numerator_column and self.denominator_column
        ):
            raise ValueError(
                f"measure {self.measure!r} needs numerator_column "
                "and denominator_column"
            )


def default_catalog() -> list[MetricDefinition]:
    """The six metrics for the CP&I-style product-innovation catalog."""
    return [
        MetricDefinition(
            name="total_revenue",
            description="Total revenue across all orders in the window.",
            owner="data-engineering",
            grain="daily",
            source_table="daily_revenue",
            measure="sum",
            measure_column="total_revenue",
            dimensions=("category", "region"),
            upstream=("silver_orders",),
        ),
        MetricDefinition(
            name="avg_order_value",
            description="Average revenue per order (total revenue / order count).",
            owner="data-engineering",
            grain="daily",
            source_table="daily_revenue",
            measure="ratio",
            numerator_column="total_revenue",
            denominator_column="order_count",
            dimensions=("category", "region"),
            upstream=("silver_orders",),
        ),
        MetricDefinition(
            name="order_count",
            description="Number of orders in the window.",
            owner="data-engineering",
            grain="daily",
            source_table="daily_revenue",
            measure="sum",
            measure_column="order_count",
            dimensions=("category", "region"),
            upstream=("silver_orders",),
        ),
        MetricDefinition(
            name="category_revenue_share",
            description="Each category's share of total revenue (0-1).",
            owner="analytics",
            grain="daily",
            source_table="daily_revenue",
            measure="share",
            numerator_column="total_revenue",
            denominator_column="total_revenue",
            dimensions=("category",),
            upstream=("silver_orders",),
        ),
        MetricDefinition(
            name="repeat_customer_rate",
            description="Share of customers with more than one order (0-1).",
            owner="analytics",
            grain="all-time",
            source_table="silver_orders",
            measure="ratio",
            numerator_column="repeat_customers",
            denominator_column="customers",
            upstream=("bronze_orders",),
        ),
        MetricDefinition(
            name="avg_units_per_order",
            description="Average units (quantity) per order.",
            owner="data-engineering",
            grain="all-time",
            source_table="silver_orders",
            measure="mean",
            measure_column="quantity",
            dimensions=(),
            upstream=("bronze_orders",),
        ),
    ]


class SemanticLayer:
    """A governed catalog of metric definitions over lakehouse tables."""

    def __init__(self, metrics: list[MetricDefinition] | None = None) -> None:
        self._metrics: dict[str, MetricDefinition] = {}
        for metric in metrics or []:
            self.register(metric)

    def register(self, metric: MetricDefinition) -> None:
        """Add a metric; a duplicate name is rejected, not overwritten."""
        if metric.name in self._metrics:
            raise ValueError(f"metric {metric.name!r} is already registered")
        self._metrics[metric.name] = metric

    def names(self) -> list[str]:
        """Registered metric names, in registration order."""
        return list(self._metrics)

    def get(self, name: str) -> MetricDefinition:
        """Return a metric definition or raise for an unknown name."""
        if name not in self._metrics:
            raise KeyError(f"unknown metric {name!r}")
        return self._metrics[name]

    def validate(self, tables: dict[str, pd.DataFrame]) -> list[str]:
        """Check every metric's source table and columns exist.

        Returns a list of problem strings; an empty list means the whole
        catalog is valid against the tables supplied.
        """
        problems: list[str] = []
        for metric in self._metrics.values():
            if metric.source_table not in tables:
                problems.append(
                    f"{metric.name}: missing source table "
                    f"{metric.source_table!r}"
                )
                continue
            frame = tables[metric.source_table]
            needed = [
                c
                for c in (
                    metric.measure_column,
                    metric.numerator_column,
                    metric.denominator_column,
                )
                if c is not None
            ]
            if metric.name == "repeat_customer_rate":
                needed = ["customer_id", "order_id"]
            for column in needed:
                if column not in frame.columns:
                    problems.append(
                        f"{metric.name}: missing column {column!r} in "
                        f"table {metric.source_table!r}"
                    )
            for dim in metric.dimensions:
                if dim not in frame.columns:
                    problems.append(
                        f"{metric.name}: missing dimension {dim!r} in "
                        f"table {metric.source_table!r}"
                    )
        return problems

    def lineage(self, name: str) -> list[str]:
        """Trace a metric back through its tables to the raw source."""
        metric = self.get(name)
        chain = [f"metric:{metric.name}", f"table:{metric.source_table}"]
        for table in metric.upstream:
            chain.append(f"table:{table}")
            chain.extend(f"table:{t}" for t in LINEAGE.get(table, []))
        return chain

    def metric_sql(self, name: str) -> str:
        """Generate the SQL a BI tool would run for this metric."""
        metric = self.get(name)
        if metric.name == "repeat_customer_rate":
            return (
                "SELECT COUNT(*) FILTER (WHERE order_count > 1) * 1.0 / "
                "NULLIF(COUNT(*), 0) AS repeat_customer_rate FROM "
                "(SELECT customer_id, COUNT(order_id) AS order_count "
                "FROM silver_orders GROUP BY customer_id) customer_orders"
            )
        table = metric.source_table
        dims = ", ".join(metric.dimensions) if metric.dimensions else ""
        select_dims = f"{dims}, " if dims else ""
        group_by = f" GROUP BY {dims}" if dims else ""
        if metric.measure == "sum":
            expr = f"SUM({metric.measure_column}) AS {metric.name}"
        elif metric.measure == "mean":
            expr = f"AVG({metric.measure_column}) AS {metric.name}"
        elif metric.measure == "count":
            expr = f"COUNT({metric.measure_column}) AS {metric.name}"
        elif metric.measure == "ratio":
            expr = (
                f"SUM({metric.numerator_column}) / NULLIF("
                f"SUM({metric.denominator_column}), 0) AS {metric.name}"
            )
        else:  # share
            expr = (
                f"SUM({metric.numerator_column}) / NULLIF(SUM("
                f"{metric.denominator_column}) OVER (), 0) AS {metric.name}"
            )
        return (
            f"SELECT {select_dims}{expr} FROM {table}{group_by} "
            f"ORDER BY {metric.name} DESC"
        )

    def compute(
        self, name: str, tables: dict[str, pd.DataFrame]
    ) -> pd.DataFrame:
        """Compute a metric from its registered source table.

        Returns one row per dimension group with a ``value`` column. A
        metric with no dimensions returns a single row.
        """
        metric = self.get(name)
        if metric.source_table not in tables:
            raise ValueError(
                f"missing source table {metric.source_table!r} for {name}"
            )
        problems = [
            p for p in self.validate(tables) if p.startswith(f"{name}:")
        ]
        if problems:
            raise ValueError("; ".join(problems))
        frame = tables[metric.source_table]
        if metric.name == "repeat_customer_rate":
            return self._repeat_customer_rate(frame)
        if metric.measure == "share":
            return self._share(metric, frame)
        if metric.measure == "ratio":
            return self._ratio(metric, frame)
        return self._aggregate(metric, frame)

    def _ratio(
        self, metric: MetricDefinition, frame: pd.DataFrame
    ) -> pd.DataFrame:
        dims = list(metric.dimensions)
        grouped = frame.groupby(dims, dropna=False).agg(
            _num=(metric.numerator_column, "sum"),
            _den=(metric.denominator_column, "sum"),
        )
        if (grouped["_den"] == 0).any():
            raise ValueError(
                f"cannot compute {metric.name}: denominator is zero"
            )
        out = grouped.reset_index()
        out["value"] = (out["_num"] / out["_den"]).round(2)
        return out.drop(columns=["_num", "_den"])

    def _aggregate(
        self, metric: MetricDefinition, frame: pd.DataFrame
    ) -> pd.DataFrame:
        dims = list(metric.dimensions)
        if not dims:
            if metric.measure == "sum":
                value = float(frame[metric.measure_column].sum())
            elif metric.measure == "mean":
                value = float(frame[metric.measure_column].mean())
            else:  # count
                value = float(frame[metric.measure_column].count())
            return pd.DataFrame([{"value": round(value, 2)}])
        if metric.measure == "sum":
            values = frame.groupby(dims, dropna=False)[metric.measure_column].sum()
        elif metric.measure == "mean":
            values = frame.groupby(dims, dropna=False)[metric.measure_column].mean()
        else:  # count
            values = frame.groupby(dims, dropna=False)[metric.measure_column].count()
        out = values.reset_index().rename(columns={metric.measure_column: "value"})
        if metric.measure == "mean":
            out["value"] = out["value"].round(2)
        else:
            out["value"] = out["value"].round(2)
        return out

    def _share(
        self, metric: MetricDefinition, frame: pd.DataFrame
    ) -> pd.DataFrame:
        dims = list(metric.dimensions)
        grouped = frame.groupby(dims, dropna=False)[metric.numerator_column].sum()
        total = float(frame[metric.denominator_column].sum())
        if total == 0:
            raise ValueError(f"cannot compute {metric.name}: total is zero")
        out = grouped.reset_index()
        out["value"] = (out[metric.numerator_column] / total).round(4)
        return out.drop(columns=[metric.numerator_column])

    def _repeat_customer_rate(self, frame: pd.DataFrame) -> pd.DataFrame:
        counts = frame.groupby("customer_id")["order_id"].count()
        customers = len(counts)
        if customers == 0:
            raise ValueError("cannot compute repeat_customer_rate: no customers")
        repeat = int((counts > 1).sum())
        return pd.DataFrame(
            [{"value": round(repeat / customers, 4)}]
        )

    def catalog_report(self, tables: dict[str, pd.DataFrame]) -> list[str]:
        """Human-readable report: catalog validity, lineage, values."""
        lines = ["SEMANTIC LAYER REPORT", ""]
        problems = self.validate(tables)
        if problems:
            lines.append(f"catalog valid: no ({len(problems)} problems)")
            lines.extend(f"  - {p}" for p in problems)
        else:
            lines.append(f"catalog valid: yes ({len(self._metrics)} metrics)")
        lines.append("")
        for name in self.names():
            metric = self.get(name)
            lines.append(
                f"{name} [{metric.grain}] owner={metric.owner} "
                f"source={metric.source_table} measure={metric.measure}"
            )
            lines.append(f"  lineage: {' -> '.join(self.lineage(name))}")
            lines.append(f"  sql: {self.metric_sql(name)}")
            try:
                result = self.compute(name, tables)
                if len(result) == 1 and not metric.dimensions:
                    lines.append(f"  value: {result['value'].iloc[0]}")
                else:
                    lines.append(f"  rows: {len(result)} groups")
                    top = result.sort_values("value", ascending=False).head(3)
                    for _, row in top.iterrows():
                        dims = ", ".join(
                            f"{d}={row[d]}" for d in metric.dimensions
                        )
                        lines.append(f"    {dims}: {row['value']}")
            except ValueError as exc:
                lines.append(f"  compute failed: {exc}")
            lines.append("")
        return lines
