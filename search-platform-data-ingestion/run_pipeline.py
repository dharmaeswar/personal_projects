"""End-to-end run: batch feed + near-real-time stream into the search index.

1. Generate the synthetic catalog and nightly batch feed (with bad rows).
2. Validate + quarantine, dedupe, build search documents, bulk-index them.
3. Drain the near-real-time event stream (price/stock updates, one new
   product, one delete, one poison event to the DLQ).
4. Reconcile source vs index (sync report) and run smoke searches.
5. Write ingestion_report.json and print a short summary.

Usage: python3 run_pipeline.py [--out-dir DIR]
"""

import argparse
import json
import time
from pathlib import Path

from search_ingest import (
    EventConsumer,
    Metrics,
    SearchIndex,
    bulk_payload,
    cleanse,
    dedupe,
    generate_catalog,
    make_batch_feed,
    make_event_stream,
    process_stream,
    sync_report,
    to_search_document,
)

SMOKE_QUERIES = ["cordless drill", "paint", "faucet", "thermostat"]


def run(out_dir):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    metrics = Metrics()

    catalog = generate_catalog()
    feed = make_batch_feed(catalog)

    started = time.perf_counter()
    valid, quarantined = cleanse(feed)
    deduped, duplicate_count = dedupe(valid)
    metrics.record_ms("batch_validate_ms", (time.perf_counter() - started) * 1000)
    metrics.count("feed_rows", len(feed))
    metrics.count("valid_rows", len(valid))
    metrics.count("quarantined_rows", len(quarantined))
    metrics.count("duplicate_rows", duplicate_count)

    documents = [to_search_document(p) for p in deduped]
    payload = bulk_payload(documents)
    assert len(payload) == 2 * len(documents), "bulk payload must pair action + source"

    index = SearchIndex()
    started = time.perf_counter()
    indexed = index.bulk_index(documents)
    metrics.record_ms("bulk_index_ms", (time.perf_counter() - started) * 1000)
    metrics.count("indexed_docs", indexed)

    events = make_event_stream(catalog)
    consumer = EventConsumer(events)
    started = time.perf_counter()
    stream = process_stream(consumer, index)
    metrics.record_ms("stream_apply_ms", (time.perf_counter() - started) * 1000)
    metrics.count("stream_events", len(events))
    metrics.count("stream_applied", stream["applied"])
    metrics.count("stream_dead_letter", len(stream["dead_letter"]))

    # Source of truth after the stream: catalog minus the deleted product,
    # plus the new product, with streamed prices applied.
    source = {p["sku"]: dict(p) for p in catalog}
    for event in events:
        if event["type"] == "price_update" and "price" in event:
            if event["sku"] in source:
                source[event["sku"]]["price"] = event["price"]
                source[event["sku"]]["updated_at"] = event["updated_at"]
        elif event["type"] == "delete_product":
            source.pop(event["sku"], None)
        elif event["type"] == "new_product":
            source[event["product"]["sku"]] = event["product"]
    sync = sync_report(list(source.values()), index)

    searches = {
        q: [{"score": s, "sku": d["sku"], "title": d["title"]} for s, d in index.search(q)]
        for q in SMOKE_QUERIES
    }

    report = {
        "feed_rows": len(feed),
        "valid_rows": len(valid),
        "quarantined_rows": len(quarantined),
        "quarantine_reasons": [q["errors"] for q in quarantined],
        "duplicate_rows": duplicate_count,
        "indexed_docs": indexed,
        "stream_events": len(events),
        "stream_applied": stream["applied"],
        "stream_skipped": stream["skipped"],
        "dead_letter": stream["dead_letter"],
        "index_stats": index.stats(),
        "sync": sync,
        "smoke_searches": searches,
        "metrics": metrics.report(),
    }
    (out_dir / "ingestion_report.json").write_text(json.dumps(report, indent=2))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", default=".")
    args = parser.parse_args()
    report = run(args.out_dir)
    print(f"feed rows: {report['feed_rows']} (valid {report['valid_rows']}, "
          f"quarantined {report['quarantined_rows']}, duplicates {report['duplicate_rows']})")
    print(f"indexed docs: {report['indexed_docs']} | stream applied: "
          f"{report['stream_applied']} | dead-letter: {len(report['dead_letter'])}")
    print(f"index stats: {report['index_stats']}")
    print(f"sync — missing: {report['sync']['missing']}, stale: {report['sync']['stale']}, "
          f"orphaned: {report['sync']['orphaned']}")
    for query, hits in report["smoke_searches"].items():
        top = hits[0]["title"] if hits else "(no hits)"
        print(f"search {query!r}: {len(hits)} hits, top: {top}")
    print(f"report written to {args.out_dir}/ingestion_report.json")


if __name__ == "__main__":
    main()
