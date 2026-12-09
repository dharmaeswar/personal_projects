"""Ingest: idempotent, retry-safe landing of recordings into the lake.

Correctness rules, matching the JD's "correct under retries,
reprocessing, and backfills":

- Idempotency: ingesting the same recording_id twice writes nothing the
  second time and returns the original result.
- Retries: a transient failure on a stream (simulated by a caller-supplied
  failure plan) retries that stream only, up to ``max_retries`` times.
- Backfill: reprocessing a date range supersedes the old files for that
  range and writes fresh ones at a bumped version — never duplicates.
- Contracts: every payload is validated against the schema registry
  before it lands; violating records go to quarantine with the reason,
  never silently dropped.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .layout import FileMeta, Manifest, checksum_of
from .recording import Recording
from .schemas import SchemaRegistry


@dataclass
class IngestResult:
    recording_id: str
    files_written: int
    rows_written: int
    bytes_written: int
    quarantined: int
    duplicate: bool = False
    retries: int = 0


@dataclass
class QuarantineRecord:
    recording_id: str
    sensor: str
    timestamp: float
    violations: list


class TransientIngestError(Exception):
    pass


class IngestService:
    def __init__(self, registry: SchemaRegistry, manifest: Manifest | None = None,
                 max_retries: int = 3):
        self.registry = registry
        self.manifest = manifest or Manifest()
        self.max_retries = max_retries
        self._ingested: dict = {}  # recording_id -> IngestResult
        self.quarantine: list = []
        self._failures: dict = {}  # (recording_id, sensor) -> fails remaining

    def plan_failure(self, recording_id: str, sensor: str, times: int = 1) -> None:
        """Test hook: make the next ``times`` writes of this stream fail."""
        self._failures[(recording_id, sensor)] = times

    def ingest(self, recording: Recording) -> IngestResult:
        if recording.recording_id in self._ingested:
            prior = self._ingested[recording.recording_id]
            return IngestResult(recording_id=recording.recording_id,
                                files_written=0, rows_written=0,
                                bytes_written=0,
                                quarantined=prior.quarantined,
                                duplicate=True, retries=prior.retries)
        files = rows = nbytes = quarantined = retries = 0
        for sensor, stream in recording.streams.items():
            schema = self.registry.current(sensor)
            good, bad = [], []
            for ts, size, payload in stream.samples:
                violations = schema.validate_record(payload)
                if violations:
                    bad.append((ts, violations))
                else:
                    good.append((ts, size, payload))
            for ts, violations in bad:
                self.quarantine.append(QuarantineRecord(
                    recording_id=recording.recording_id, sensor=sensor,
                    timestamp=ts, violations=violations))
            quarantined += len(bad)
            if not good:
                continue
            attempt = 0
            while True:
                try:
                    self._write_stream(recording, sensor, good)
                    break
                except TransientIngestError:
                    attempt += 1
                    retries += 1
                    if attempt > self.max_retries:
                        raise
            files += 1
            rows += len(good)
            nbytes += sum(size for _, size, _ in good)
        result = IngestResult(recording_id=recording.recording_id,
                              files_written=files, rows_written=rows,
                              bytes_written=nbytes, quarantined=quarantined,
                              retries=retries)
        self._ingested[recording.recording_id] = result
        return result

    def _write_stream(self, recording: Recording, sensor: str, good: list) -> None:
        key = (recording.recording_id, sensor)
        if self._failures.get(key, 0) > 0:
            self._failures[key] -= 1
            raise TransientIngestError(f"transient write failure: {sensor}")
        timestamps = [ts for ts, _, _ in good]
        meta = FileMeta(
            path=(f"date={recording.date}/vehicle={recording.vehicle_id}/"
                  f"sensor={sensor}/part-{recording.recording_id}.jsonl"),
            sensor=sensor, date=recording.date,
            vehicle_id=recording.vehicle_id, rows=len(good),
            bytes_total=sum(size for _, size, _ in good),
            min_ts=min(timestamps), max_ts=max(timestamps),
            checksum=checksum_of([p for _, _, p in good]))
        self.manifest.add(meta)

    def backfill(self, recordings: list, date: str) -> list:
        """Reprocess every recording for ``date``: supersede old files,
        ingest fresh. Returns the new IngestResults."""
        for meta in self.manifest.live_files(date=date):
            meta.superseded = True
        results = []
        for rec in recordings:
            if rec.date != date:
                continue
            self._ingested.pop(rec.recording_id, None)
            results.append(self.ingest(rec))
        return results
