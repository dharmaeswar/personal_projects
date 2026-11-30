"""Telemetry data-pipeline module — streaming ingest, Spark-style
transforms, partitioned warehouse sink and observability for
network-device telemetry.

Added Nov 30, 2026 for the Cisco Senior Software Engineer, Data
Pipelines application (req 2022467). Local simulation only: no real
Kafka, Spark, Flink, Kubernetes or Elasticsearch service is called.
"""

from .events import TelemetryReading, generate_readings, validate_reading
from .ingest import TELEMETRY_TOPIC, IngestResult, ingest_batch, produce_readings
from .observability import (Alert, ObservabilityReport, PipelineMetrics,
                            evaluate_pipeline_alerts, observe)
from .sink import index_documents, load_windows, table_for
from .transforms import (TransformResult, WindowAggregate, counter_deltas,
                         counter_rates, dedupe, transform, tumbling_windows)

__all__ = [
    "Alert", "IngestResult", "ObservabilityReport", "PipelineMetrics",
    "TELEMETRY_TOPIC", "TelemetryReading", "TransformResult",
    "WindowAggregate", "counter_deltas", "counter_rates", "dedupe", "evaluate_pipeline_alerts",
    "generate_readings", "index_documents", "ingest_batch", "load_windows",
    "observe", "produce_readings", "table_for", "transform",
    "tumbling_windows", "validate_reading",
]
