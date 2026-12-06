"""Search Platform Data Ingestion.

Batch + near-real-time ingestion for a retail search platform, modelled on
the Lowe's Sr Software Engineer - Search Platform (Data Ingestion) role:
nightly catalog feeds and live price/stock events are validated, turned
into search documents, and indexed into a local search index that mirrors
the OpenSearch/Elasticsearch document + inverted-index model.

Runs locally with the standard library only. No OpenSearch/Elasticsearch
cluster, GCP service (Beam/Dataflow/Pub/Sub/BigQuery), or broker is called,
and this project does not claim production operation of any of them. The
mapping from each local piece to the production equivalent is in README.md.
All data is synthetic and seeded (seed 42).
"""

from .catalog import CATEGORIES, generate_catalog, make_batch_feed, make_event_stream
from .documents import bulk_payload, to_search_document
from .index import SearchIndex
from .observability import Metrics
from .streaming import EventConsumer, process_stream
from .sync import sync_report
from .validate import cleanse, dedupe, validate_product

__all__ = [
    "CATEGORIES",
    "EventConsumer",
    "Metrics",
    "SearchIndex",
    "bulk_payload",
    "cleanse",
    "dedupe",
    "generate_catalog",
    "make_batch_feed",
    "make_event_stream",
    "process_stream",
    "sync_report",
    "to_search_document",
    "validate_product",
]
