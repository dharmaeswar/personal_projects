"""Enterprise Data Services Platform.

Builds the enterprise data services a Data Engineer sr would own: batch and
real-time pipelines feeding a governed data foundation, exposed to analytics
and applications through versioned SOA-style services, with data-quality
checks, governance and retention, orchestration, and operational monitoring.

Runs locally with pandas + Parquet + SQLite. It does NOT pretend a Spark
cluster, a NoSQL cluster, or a cloud run happened: every pandas operation
names the Spark operation it mirrors, SQLite stands in for the NoSQL
operational store, and the Terraform-free local run provisions nothing.
"""

from . import events, governance, ingest, ops, orchestration, quality, services, store, transforms

__all__ = [
    "events",
    "governance",
    "ingest",
    "ops",
    "orchestration",
    "quality",
    "services",
    "store",
    "transforms",
]
