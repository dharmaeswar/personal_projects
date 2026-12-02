"""BigQuery cost and performance estimator.

Maps to the JD duty "optimize cost and performance at the implementation
level: query tuning, storage format choices (Parquet/Avro), lifecycle
policies for Cloud Storage, and recommend reservation/slot sizing for
BigQuery".

Everything here is a local estimate over the in-memory warehouse — no
BigQuery service is called and no real billing data is read. The rates
used are BigQuery's published on-demand list prices at the time of
writing (analysis $6.25 per TB scanned, active storage $0.02 per GB
per month, 10 MB minimum billed per query); they are inputs to the
estimate, not a claim that a cloud run happened or that these prices
are current. If Google changes list prices, only the constants below
change — the math stays the same.

- Partition pruning: a query that filters on ``event_date`` scans only
  the matching date partitions instead of the whole table, so the
  saving is (full bytes - pruned bytes) / full bytes.
- Slot sizing: on-demand pricing is cheapest for spiky, low-volume
  scanning; a flat-rate slot reservation wins once daily scanned
  volume is steady and large. The tiers below are rules of thumb for
  the recommendation, not a purchase.
"""

from __future__ import annotations

# BigQuery published on-demand list prices (USD), used as estimate inputs.
ON_DEMAND_USD_PER_TB = 6.25
ACTIVE_STORAGE_USD_PER_GB_MONTH = 0.02
MIN_BILLABLE_BYTES_PER_QUERY = 10 * 1024 * 1024  # 10 MB minimum per query
BYTES_PER_TB = 10**12
BYTES_PER_GB = 10**9

# Rough stored size of one fact-table row, by column type. A real
# BigQuery table stores columns compressed (Parquet/Avro-style columnar
# layout), so this is an upper-bound estimate for planning, not a
# measured size.
FIXED_BYTES_PER_ROW = 64  # timestamps, numerics, row overhead
STRING_COLUMNS = ("event_id", "shipment_id", "hub_code", "scan_type", "source_system")


def estimate_row_bytes(row: dict) -> int:
    """Estimated stored bytes for one warehouse row."""
    total = FIXED_BYTES_PER_ROW
    for col in STRING_COLUMNS:
        value = row.get(col)
        if value is not None:
            total += len(str(value))
    extras = row.get("extras")
    if isinstance(extras, dict):
        total += sum(len(str(k)) + len(str(v)) for k, v in extras.items())
    return total


def partition_sizes(partitions: dict[str, list[dict]]) -> dict[str, int]:
    """Estimated stored bytes per date partition."""
    return {
        date: sum(estimate_row_bytes(row) for row in rows)
        for date, rows in partitions.items()
    }


def scan_bytes(partition_bytes: dict[str, int], dates: list[str] | None = None) -> int:
    """Bytes a query scans.

    With ``dates`` given, only those partitions are scanned (partition
    pruning on ``event_date``). Without dates, the whole table is scanned.
    """
    if dates is None:
        return sum(partition_bytes.values())
    return sum(partition_bytes.get(date, 0) for date in dates)


def query_cost_usd(bytes_scanned: int) -> float:
    """On-demand analysis cost for one query, with the 10 MB minimum."""
    billable = max(bytes_scanned, MIN_BILLABLE_BYTES_PER_QUERY)
    return round(billable / BYTES_PER_TB * ON_DEMAND_USD_PER_TB, 6)


def monthly_storage_usd(total_bytes: int) -> float:
    """Active-storage cost for one month at the published per-GB rate."""
    return round(total_bytes / BYTES_PER_GB * ACTIVE_STORAGE_USD_PER_GB_MONTH, 6)


def pruning_saving_pct(partition_bytes: dict[str, int], dates: list[str]) -> float:
    """Share of scan cost avoided by pruning to ``dates`` (0-100)."""
    full = scan_bytes(partition_bytes)
    if full == 0:
        return 0.0
    pruned = scan_bytes(partition_bytes, dates)
    return round((full - pruned) / full * 100, 1)


def recommend_slots(avg_daily_tb_scanned: float) -> str:
    """Slot-reservation recommendation from average daily scanned TB.

    Thresholds are planning rules of thumb: on-demand below 0.1 TB/day,
    a 100-slot baseline reservation for steady low-volume scanning,
    autoscale reservations above 1 TB/day, and a capacity review above
    10 TB/day.
    """
    if avg_daily_tb_scanned < 0.1:
        return "on-demand (no reservation): scanned volume is too low for slots to pay off"
    if avg_daily_tb_scanned < 1.0:
        return "100 baseline slots: steady low-volume scanning beats on-demand here"
    if avg_daily_tb_scanned < 10.0:
        return "500 slots with autoscale: reservation plus headroom for peak days"
    return "1000+ slots: capacity review — reservation sizing needs a workload audit"
