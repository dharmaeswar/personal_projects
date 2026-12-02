"""Pipeline orchestration: ingest -> QC -> store -> summary."""

from __future__ import annotations

from datetime import date

from .analysis import anomaly_summary, daily_summary
from .ingest import Observation, parse_records
from .qc import run_qc
from .store import list_chunks, write_chunk


def process_batch(raw_records: list[dict], store_root: str) -> dict:
    """Run one batch of raw buoy records end to end.

    Returns a report with parse errors, QC counts, chunks written, and
    per-day summaries. Parse errors never abort the batch.
    """
    observations, errors = parse_records(raw_records)
    checked = run_qc(observations)

    written = []
    for station_id, day in sorted({(o.station_id, o.timestamp.date())
                                   for o in checked}):
        manifest = write_chunk(store_root, station_id, day, checked)
        written.append(manifest)

    summaries = []
    for station_id, day in sorted({(o.station_id, o.timestamp.date())
                                   for o in checked}):
        summaries.append(daily_summary(station_id, day, checked))

    return {
        "received": len(raw_records),
        "parsed": len(checked),
        "parse_errors": errors,
        "qc": anomaly_summary(checked),
        "chunks_written": len(written),
        "daily_summaries": summaries,
    }


def reprocess_store(store_root: str) -> list[dict]:
    """Recompute daily summaries for every chunk already in the store."""
    from .store import query
    summaries = []
    for station_id, day in list_chunks(store_root):
        rows = query(store_root, station_id, day, day)
        summaries.append(daily_summary(station_id, day, rows))
    return summaries
