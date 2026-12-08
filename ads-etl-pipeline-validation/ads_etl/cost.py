"""Cost model and cost-optimization recommendations for the ad ETL pipeline.

The pipeline runs locally on synthetic data, so every dollar figure here
is a planning model, not a cloud bill: all rates are explicit parameters
with stated defaults, labelled illustrative, and the row counts and
timings come from a real run of the pipeline (see ``run_cost.py``).
The module answers the question a data engineer asks before a pipeline
scales: what does each stage cost, where is the waste, and which change
pays for itself.

Two kinds of cost are modelled:

- **Scan cost** — proportional to the bytes read. Partition pruning
  cuts it directly: a query that touches 7 of 77 daily partitions
  pays for 7/77 of a full scan.
- **Compute cost** — proportional to the seconds a stage runs.

On top of the arithmetic, ``recommendations`` applies the rules a
pipeline owner applies by hand: push filters before the expensive
stage, stop paying twice for quarantined rows, and replace a full
refresh with an incremental load when only a slice of the data
changed.
"""

from __future__ import annotations

from dataclasses import dataclass, field

BYTES_PER_TB = 1024 ** 4
SECONDS_PER_HOUR = 3600


@dataclass(frozen=True)
class CostRates:
    """Unit rates for the cost model.

    Defaults are illustrative planning rates, not any vendor's price
    list. Pass explicit rates when a real price list is available.
    """

    scan_rate_per_tb: float = 5.00       # $ per TB scanned
    compute_rate_per_hour: float = 0.40  # $ per compute-hour
    storage_rate_per_gb_month: float = 0.023  # $ per GB stored per month


@dataclass
class StageCost:
    """Measured inputs for one pipeline stage plus its modelled cost."""

    name: str
    rows_scanned: int
    bytes_per_row: float
    compute_seconds: float
    partitions_total: int = 1
    partitions_scanned: int = 1
    rows_dropped: int = 0  # rows read then discarded by this stage

    def __post_init__(self) -> None:
        if self.rows_scanned < 0 or self.bytes_per_row < 0:
            raise ValueError("rows_scanned and bytes_per_row must be >= 0")
        if self.compute_seconds < 0:
            raise ValueError("compute_seconds must be >= 0")
        if not 0 <= self.partitions_scanned <= max(self.partitions_total, 1):
            raise ValueError(
                "partitions_scanned must be between 0 and partitions_total"
            )
        if self.rows_dropped < 0 or self.rows_dropped > self.rows_scanned:
            raise ValueError("rows_dropped must be between 0 and rows_scanned")

    @property
    def tb_scanned(self) -> float:
        return (self.rows_scanned * self.bytes_per_row) / BYTES_PER_TB

    def scan_cost(self, rates: CostRates) -> float:
        return self.tb_scanned * rates.scan_rate_per_tb

    def compute_cost(self, rates: CostRates) -> float:
        return (self.compute_seconds / SECONDS_PER_HOUR) * rates.compute_rate_per_hour

    def total_cost(self, rates: CostRates) -> float:
        return self.scan_cost(rates) + self.compute_cost(rates)

    @property
    def drop_rate(self) -> float:
        if not self.rows_scanned:
            return 0.0
        return self.rows_dropped / self.rows_scanned

    @property
    def pruning_ratio(self) -> float:
        """Share of partitions skipped (1.0 = full scan, 0.0 = nothing read)."""
        if not self.partitions_total:
            return 0.0
        return 1.0 - (self.partitions_scanned / self.partitions_total)


def pruning_savings(stage: StageCost, rates: CostRates) -> float:
    """Dollars saved by partition pruning versus scanning every partition.

    A stage that scans all its partitions saves nothing; a stage that
    scans a slice saves the matching share of its scan cost.
    """
    if stage.partitions_total <= 1:
        return 0.0
    full_scan_tb = (
        stage.rows_scanned * stage.bytes_per_row / BYTES_PER_TB
    ) / max(stage.partitions_scanned, 1) * stage.partitions_total
    return max(full_scan_tb - stage.tb_scanned, 0.0) * rates.scan_rate_per_tb


@dataclass(frozen=True)
class RefreshComparison:
    """Full-refresh cost versus incremental cost for one table rebuild."""

    full_cost: float
    incremental_cost: float
    changed_rows: int
    total_rows: int

    @property
    def savings(self) -> float:
        return max(self.full_cost - self.incremental_cost, 0.0)

    @property
    def savings_pct(self) -> float:
        if not self.full_cost:
            return 0.0
        return self.savings / self.full_cost

    @property
    def recommendation(self) -> str:
        if self.savings_pct >= 0.20:
            return "incremental"
        return "full-refresh"


def compare_refresh(
    full_rows: int,
    changed_rows: int,
    bytes_per_row: float,
    full_compute_seconds: float,
    rates: CostRates,
) -> RefreshComparison:
    """Compare rebuilding a table from scratch against an incremental load.

    The incremental load scans only the changed rows and runs the
    compute for roughly the changed share of the work (floor of 5% of
    full compute, for the fixed overhead of starting the job).
    """
    if full_rows < 0 or changed_rows < 0 or changed_rows > full_rows:
        raise ValueError("require 0 <= changed_rows <= full_rows")
    if bytes_per_row < 0 or full_compute_seconds < 0:
        raise ValueError("bytes_per_row and full_compute_seconds must be >= 0")
    full = StageCost(
        name="full refresh",
        rows_scanned=full_rows,
        bytes_per_row=bytes_per_row,
        compute_seconds=full_compute_seconds,
    ).total_cost(rates)
    incremental_seconds = max(
        full_compute_seconds * (changed_rows / full_rows) if full_rows else 0.0,
        0.05 * full_compute_seconds,
    )
    incremental = StageCost(
        name="incremental",
        rows_scanned=changed_rows,
        bytes_per_row=bytes_per_row,
        compute_seconds=incremental_seconds,
    ).total_cost(rates)
    return RefreshComparison(
        full_cost=full,
        incremental_cost=incremental,
        changed_rows=changed_rows,
        total_rows=full_rows,
    )


@dataclass
class CostPlan:
    """Per-stage costs plus the recommendations that follow from them."""

    stages: list[StageCost] = field(default_factory=list)
    rates: CostRates = field(default_factory=CostRates)
    recommendations: list[str] = field(default_factory=list)

    @property
    def total_cost(self) -> float:
        return sum(s.total_cost(self.rates) for s in self.stages)

    @property
    def total_scan_cost(self) -> float:
        return sum(s.scan_cost(self.rates) for s in self.stages)

    @property
    def total_compute_cost(self) -> float:
        return sum(s.compute_cost(self.rates) for s in self.stages)

    def to_dict(self) -> dict:
        return {
            "rates": {
                "scan_rate_per_tb": self.rates.scan_rate_per_tb,
                "compute_rate_per_hour": self.rates.compute_rate_per_hour,
                "storage_rate_per_gb_month": self.rates.storage_rate_per_gb_month,
            },
            "stages": [
                {
                    "name": s.name,
                    "rows_scanned": s.rows_scanned,
                    "bytes_per_row": round(s.bytes_per_row, 1),
                    "compute_seconds": round(s.compute_seconds, 4),
                    "partitions_total": s.partitions_total,
                    "partitions_scanned": s.partitions_scanned,
                    "scan_cost": round(s.scan_cost(self.rates), 9),
                    "compute_cost": round(s.compute_cost(self.rates), 9),
                    "total_cost": round(s.total_cost(self.rates), 9),
                }
                for s in self.stages
            ],
            "total_scan_cost": round(self.total_scan_cost, 9),
            "total_compute_cost": round(self.total_compute_cost, 9),
            "total_cost": round(self.total_cost, 9),
            "recommendations": self.recommendations,
        }

    def report_lines(self) -> list[str]:
        lines = ["Pipeline cost (illustrative planning rates, not a cloud bill):"]
        for s in self.stages:
            lines.append(
                f"  {s.name}: {s.rows_scanned} rows scanned, "
                f"{s.tb_scanned:.6f} TB, {s.compute_seconds:.3f}s compute — "
                f"scan ${s.scan_cost(self.rates):.9f}, "
                f"compute ${s.compute_cost(self.rates):.9f}, "
                f"total ${s.total_cost(self.rates):.9f}"
            )
        lines.append(f"  total scan cost: ${self.total_scan_cost:.9f}")
        lines.append(f"  total compute cost: ${self.total_compute_cost:.9f}")
        lines.append(f"  total pipeline cost per run: ${self.total_cost:.9f}")
        if self.recommendations:
            lines.append("Recommendations:")
            for rec in self.recommendations:
                lines.append(f"  - {rec}")
        return lines


def build_recommendations(
    stages: list[StageCost],
    rates: CostRates,
    quarantine_rows: int = 0,
    bronze_rows: int = 0,
) -> list[str]:
    """Rule-based cost recommendations from measured stage costs.

    Rules, in the order a pipeline owner checks them:

    1. A stage that drops more than 20% of the rows it reads is paying
       to scan rows it throws away — push the filter earlier.
    2. A stage that scans every partition while a dated slice would do
       is paying for a full scan — partition-prune the read.
    3. Quarantined rows are scanned, checked, and stored, then reworked
       by hand — a high quarantine rate is a source-fix, not a
       pipeline cost to accept.
    4. The most expensive stage is named, so the first optimisation
       goes where the money is.
    """
    recs: list[str] = []
    for s in stages:
        if s.drop_rate > 0.20:
            recs.append(
                f"{s.name} drops {s.drop_rate:.0%} of the rows it scans "
                f"({s.rows_dropped} of {s.rows_scanned}) — push the filter "
                "upstream so those rows are never read."
            )
        if s.partitions_total > 1 and s.partitions_scanned == s.partitions_total:
            slice_partitions = max(s.partitions_total // 10, 1)
            saved = s.scan_cost(rates) * (
                1 - slice_partitions / s.partitions_total
            )
            recs.append(
                f"{s.name} scans all {s.partitions_total} partitions — "
                "partition-prune the read to the dates the query needs; "
                f"a {slice_partitions}-partition slice "
                f"({slice_partitions / s.partitions_total:.0%} of the table) "
                f"would save about ${saved:.9f} of scan cost per run."
            )
    if bronze_rows and quarantine_rows / bronze_rows > 0.05:
        recs.append(
            f"Quarantine rate is {quarantine_rows / bronze_rows:.1%} "
            f"({quarantine_rows} of {bronze_rows} bronze rows) — quarantined "
            "rows are scanned, checked, stored, then reworked by hand, so "
            "fix the worst source violation instead of paying for it twice."
        )
    if stages:
        priciest = max(stages, key=lambda s: s.total_cost(rates))
        recs.append(
            f"Most expensive stage is {priciest.name} at "
            f"${priciest.total_cost(rates):.9f} per run "
            f"({priciest.total_cost(rates) / max(sum(s.total_cost(rates) for s in stages), 1e-12):.0%} "
            "of the pipeline) — optimise here first."
        )
    return recs


def build_cost_plan(
    stages: list[StageCost],
    rates: CostRates | None = None,
    quarantine_rows: int = 0,
    bronze_rows: int = 0,
) -> CostPlan:
    rates = rates or CostRates()
    return CostPlan(
        stages=list(stages),
        rates=rates,
        recommendations=build_recommendations(
            stages, rates, quarantine_rows=quarantine_rows, bronze_rows=bronze_rows
        ),
    )
