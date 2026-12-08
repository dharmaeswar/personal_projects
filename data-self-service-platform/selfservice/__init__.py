"""Data Self-Service Platform.

A self-service data-ingestion application in the shape of the CVS Health
posting it was built for: domain teams upload client files, map them to a
standardized data model, define transformation rules, and get data-quality
checks, LLM-assisted field mapping (with guardrails and an evaluation
framework), and monitoring/incident handling.

All data is synthetic and seeded. No real client, patient, or CVS data is
used. The warehouse runs locally on SQLite as a stand-in for Snowflake;
the production DDL in ``selfservice/snowflake.py`` is Snowflake SQL and is
validated structurally by the test suite. The mapping suggester is a
deterministic scorer with the same interface a live LLM call plugs into —
no live LLM is called, and the README says so wherever the mapping is made.
"""

__all__ = ["models", "mapping", "ingest", "transforms", "quality", "monitoring", "snowflake"]
