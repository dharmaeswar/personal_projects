"""Detection-as-code engine for security telemetry.

Pipeline: ingest synthetic telemetry (identity, cloud audit, endpoint,
build/CI) -> normalize into one schema -> enrich -> evaluate detection
rules -> dedupe alerts -> write findings to SQLite and JSON.

All data is synthetic and seeded. No real users, hosts, credentials, or
production systems are involved. Response actions are simulated: nothing
here revokes a real credential or isolates a real host.
"""
from __future__ import annotations

__all__ = ["telemetry", "normalize", "rules", "respond", "investigate", "pipeline", "emulation", "cloud_segmentation"]
