"""End-to-end orchestration: ingest -> stream -> validate -> load.

One run: flat files and the paginated REST feed are read, every
record is published to the Kafka-style topic, a consumer group
validates and normalizes each record (EHR interface), valid records
load into the SQL store, failures land in the DLQ or quarantine,
and the run ends with a manifest and a reconciliation report.
"""

import json
import uuid

from . import broker as broker_mod
from . import ehr, monitoring, quality, sources, transform

KNOWN_CODES = {
    "temperature", "temp", "heart_rate", "blood_pressure_systolic",
    "blood_pressure_diastolic", "hemoglobin", "hba1c", "ldl_cholesterol",
    "encounter", "assessment", "weight", "spo2",
}


def run(data_dir, run_id=None):
    run_id = run_id or f"run-{uuid.uuid4().hex[:8]}"
    metrics = monitoring.Metrics()
    broker = broker_mod.Broker()
    topic = broker.topic("ehr-events", partitions=3)
    group = broker_mod.ConsumerGroup("dataflow-consumers")
    conn = transform.connect()

    # Ingest: flat files + paginated REST feed.
    all_records = []
    for path, name in ((f"{data_dir}/visits.csv", "visits-file"),
                       (f"{data_dir}/encounters.jsonl", "encounters-file")):
        records, errors = sources.read_flat_file(path, name)
        metrics.inc("source_rows", len(records))
        metrics.inc("file_errors", len(errors))
        metrics.inc("errors", len(errors))
        all_records.extend(records)
    pages = sources.load_rest_fixture(f"{data_dir}/referrals.json")
    client = sources.PaginatedRestClient(pages, fail_on_page=1)
    rest_records = client.fetch_all("referrals-api")
    metrics.inc("source_rows", len(rest_records))
    metrics.inc("rest_retries", client.retries_used)
    all_records.extend(rest_records)

    # Stream: publish every record to the topic, keyed by patient.
    for record in all_records:
        topic.produce(record.get("patient_id") or record.get("patient") or "unknown", record)
    metrics.inc("published", topic.size())

    # Consume: validate, normalize via the EHR interface, collect.
    staged, quarantined = [], []
    seen_ids = set()

    def handle(raw):
        failures = quality.check_record(raw, seen_ids, KNOWN_CODES)
        if failures:
            quarantined.append({"record": raw, "failed_rules": failures})
            metrics.inc("quarantined")
            return
        try:
            staged.append(ehr.normalize(raw))
        except ehr.EhrError as exc:
            quarantined.append({"record": raw, "failed_rules": [f"ehr:{exc}"]})
            metrics.inc("quarantined")

    result = broker_mod.consume_all(topic, group, handle)
    metrics.inc("consumed", result["processed"])
    metrics.inc("dlq", result["dlq"])
    metrics.inc("errors", result["dlq"])

    # Load: idempotent SQL insert + reconciliation.
    loaded = transform.load_records(conn, staged, source="ehr-events")
    metrics.inc("loaded", loaded)
    reconciliation = transform.reconcile(
        metrics.counters["source_rows"], loaded,
        len(quarantined), result["dlq"],
    )
    transform.log_run(conn, run_id, metrics.counters["source_rows"],
                      loaded, len(quarantined), result["dlq"])
    lag = group.total_lag(broker.topics())
    alerts = metrics.check_thresholds(lag)

    manifest = {
        "run_id": run_id,
        "metrics": metrics.snapshot(),
        "reconciliation": reconciliation,
        "per_patient_counts": [
            {"patient_id": p, "record_type": t, "count": c}
            for p, t, c in transform.per_patient_counts(conn)
        ],
        "dlq": topic.dlq,
        "quarantined": quarantined,
        "alerts": alerts,
        "lag": lag,
    }
    return manifest


def main():
    import os
    data_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
    manifest = run(data_dir)
    print(json.dumps(manifest, indent=2, default=str))


if __name__ == "__main__":
    main()
