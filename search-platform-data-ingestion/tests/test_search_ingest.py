"""Tests for the Search Platform Data Ingestion pipeline."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from search_ingest import (  # noqa: E402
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
    validate_product,
)
from search_ingest.observability import percentile  # noqa: E402
from search_ingest.streaming import apply_event  # noqa: E402
from run_pipeline import run  # noqa: E402


def _product(**overrides):
    base = {
        "sku": "SKU-1000", "title": "Cordless Drill Kit 1", "brand": "Craftsman",
        "category": "Tools", "price": 99.99, "stock": 10, "rating": 4.5,
        "updated_at": "2026-12-04T00:00:00Z",
    }
    base.update(overrides)
    return base


# --- catalog ---

def test_catalog_is_deterministic_and_sized():
    assert generate_catalog() == generate_catalog()
    assert len(generate_catalog()) == 60
    assert len({p["sku"] for p in generate_catalog()}) == 60


def test_batch_feed_plants_four_bad_rows():
    feed = make_batch_feed(generate_catalog())
    assert len(feed) == 65
    _, quarantined = cleanse(feed)
    assert len(quarantined) == 4  # missing price, negative price, bad category, missing title
    # the 5th planted row is a duplicate SKU: valid, caught by dedupe instead
    valid, _ = cleanse(feed)
    assert len(valid) == 61


# --- validation ---

def test_validate_accepts_good_product():
    assert validate_product(_product()) == []


def test_validate_rejects_missing_price_negative_price_bad_category():
    assert any("missing price" in e for e in validate_product(_product(price=None)))
    assert any("positive" in e for e in validate_product(_product(price=-5)))
    assert any("unknown category" in e for e in validate_product(_product(category="Spaceships")))
    assert any("rating" in e for e in validate_product(_product(rating=9.9)))


def test_cleanse_quarantines_with_reasons_and_keeps_valid():
    valid, quarantined = cleanse([_product(), _product(sku="SKU-9001", price=None)])
    assert len(valid) == 1 and len(quarantined) == 1
    assert quarantined[0]["errors"]


def test_dedupe_keeps_last_row_and_counts_duplicates():
    rows, dupes = dedupe([_product(price=10.0), _product(price=20.0)])
    assert dupes == 1 and len(rows) == 1 and rows[0]["price"] == 20.0


# --- documents ---

def test_to_search_document_shape():
    doc = to_search_document(_product())
    assert doc["in_stock"] is True
    assert doc["search_text"] == "cordless drill kit 1 craftsman tools"
    assert to_search_document(_product(stock=0))["in_stock"] is False


def test_bulk_payload_pairs_action_and_source():
    payload = bulk_payload([to_search_document(_product())])
    assert len(payload) == 2
    assert payload[0] == {"index": {"_index": "products", "_id": "SKU-1000"}}
    assert payload[1]["sku"] == "SKU-1000"


# --- index ---

def test_index_search_ranks_matching_docs():
    index = SearchIndex()
    index.bulk_index([to_search_document(_product()),
                      to_search_document(_product(sku="SKU-1001", title="Interior Latex Paint 2",
                                                  brand="Behr", category="Paint"))])
    hits = index.search("cordless drill")
    assert len(hits) == 1 and hits[0][1]["sku"] == "SKU-1000"
    assert index.search("paint")[0][1]["sku"] == "SKU-1001"
    assert index.search("spaceships") == []


def test_index_upsert_replaces_terms():
    index = SearchIndex()
    index.index_document(to_search_document(_product()))
    index.index_document(to_search_document(_product(title="Interior Latex Paint 9")))
    assert index.search("drill") == []
    assert index.search("paint")[0][1]["sku"] == "SKU-1000"
    assert index.stats()["doc_count"] == 1


def test_index_delete_removes_doc_and_terms():
    index = SearchIndex()
    index.index_document(to_search_document(_product()))
    assert index.delete("SKU-1000") is True
    assert index.delete("SKU-1000") is False
    assert index.search("drill") == []


def test_index_stats():
    index = SearchIndex()
    index.bulk_index([to_search_document(_product())])
    stats = index.stats()
    assert stats["doc_count"] == 1 and stats["vocabulary_size"] > 0
    assert stats["avg_terms_per_doc"] > 0


# --- streaming ---

def test_consumer_commit_and_redelivery():
    consumer = EventConsumer([{"type": "x"}, {"type": "y"}])
    batch = consumer.poll(1)
    assert len(batch) == 1 and batch[0][0] == 0
    consumer.reset_to_committed()
    assert consumer.poll(1)[0][0] == 0  # uncommitted batch is re-delivered
    consumer.commit(0)
    assert consumer.poll(1)[0][0] == 1
    assert consumer.pending == 1


def test_apply_price_update_changes_index():
    index = SearchIndex()
    index.index_document(to_search_document(_product()))
    status, _ = apply_event(index, {"type": "price_update", "sku": "SKU-1000", "price": 79.99})
    assert status == "applied" and index.docs["SKU-1000"]["price"] == 79.99


def test_apply_poison_event_is_quarantined():
    index = SearchIndex()
    status, detail = apply_event(index, {"type": "price_update", "sku": "SKU-9999"})
    assert status == "quarantined"
    assert "bad price_update" in detail


def test_apply_unknown_sku_is_skipped():
    index = SearchIndex()
    status, _ = apply_event(index, {"type": "stock_update", "sku": "SKU-9999", "stock": 3})
    assert status == "skipped"


def test_process_stream_applies_events_and_dlqs_poison():
    catalog = generate_catalog()
    index = SearchIndex()
    index.bulk_index([to_search_document(p) for p in catalog])
    result = process_stream(EventConsumer(make_event_stream(catalog)), index)
    assert result["applied"] == 14  # 12 updates + 1 new + 1 delete
    assert len(result["dead_letter"]) == 1
    assert "SKU-2001" in index.docs  # new product landed
    assert catalog[5]["sku"] not in index.docs  # deleted product gone
    assert index.docs[catalog[0]["sku"]]["price"] == round(catalog[0]["price"] * 0.9, 2)


# --- sync ---

def test_sync_report_finds_missing_stale_orphaned():
    catalog = generate_catalog()
    index = SearchIndex()
    index.bulk_index([to_search_document(p) for p in catalog[:10]])
    index.index_document(to_search_document(_product(sku="SKU-9999", title="Ghost Item")))
    stale = dict(catalog[0])
    stale["updated_at"] = "2026-12-05T00:00:00Z"
    report = sync_report([stale] + catalog[1:11], index)
    assert catalog[0]["sku"] in report["stale"]
    assert catalog[10]["sku"] in report["missing"]
    assert "SKU-9999" in report["orphaned"]


# --- observability ---

def test_percentile_nearest_rank():
    assert percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 50) == 5
    assert percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 95) == 10
    assert percentile([], 95) is None


def test_metrics_report_counts_and_latencies():
    metrics = Metrics()
    metrics.count("indexed_docs", 60)
    metrics.record_ms("bulk_index_ms", 4.0)
    metrics.record_ms("bulk_index_ms", 8.0)
    report = metrics.report()
    assert report["indexed_docs"] == 60
    assert report["bulk_index_ms_p50_ms"] == 4.0
    assert report["bulk_index_ms_p95_ms"] == 8.0


# --- end to end ---

def test_full_pipeline_run(tmp_path):
    report = run(tmp_path)
    assert report["feed_rows"] == 65
    assert report["valid_rows"] == 61
    assert report["quarantined_rows"] == 4
    assert report["duplicate_rows"] == 1
    assert report["indexed_docs"] == 60  # 61 valid, 1 duplicate SKU removed
    assert report["stream_applied"] == 14
    assert len(report["dead_letter"]) == 1
    assert report["sync"]["missing"] == []
    assert report["sync"]["stale"] == []
    assert report["sync"]["orphaned"] == []
    assert report["smoke_searches"]["thermostat"][0]["sku"] == "SKU-2001"
    assert (tmp_path / "ingestion_report.json").exists()
    saved = json.loads((tmp_path / "ingestion_report.json").read_text())
    assert saved["indexed_docs"] == 60
