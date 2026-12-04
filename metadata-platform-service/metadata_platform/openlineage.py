"""OpenLineage export: lineage edges as OpenLineage run events.

The platform's lineage graph is the source of truth; this module renders
it in the OpenLineage event shape (job namespace + name, run id, input and
output datasets) so a lineage consumer such as Marquez, DataHub, or
OpenMetadata can ingest it without knowing the platform's internals.

Honest limit: this builds the JSON event documents only. Nothing here
sends them to a Marquez server or any other lineage backend, and no live
OpenLineage run is claimed.
"""
from __future__ import annotations

import json
import uuid

PRODUCER = "https://github.com/dharmaeswar/personal_projects/metadata-platform-service"
SCHEMA_URL = "https://openlineage.io/spec/2-0-2/OpenLineage.json"


def _run_id(namespace, job_name):
    """Deterministic run id so the same edge always exports the same event."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"{namespace}:{job_name}"))


def edge_to_event(graph, source_id, derived_id, relation, namespace,
                  producer=PRODUCER):
    """One OpenLineage COMPLETE event for a single lineage edge."""
    source = graph.node(source_id)
    derived = graph.node(derived_id)
    job_name = f"{derived_id}"
    return {
        "eventType": "COMPLETE",
        "eventTime": "2026-12-04T00:00:00.000Z",
        "run": {"runId": _run_id(namespace, job_name)},
        "job": {
            "namespace": namespace,
            "name": job_name,
            "facets": {
                "documentation": {
                    "_producer": producer,
                    "_schemaURL": SCHEMA_URL,
                    "description": (
                        f"Lineage edge {source_id} -> {derived_id} "
                        f"({relation}); source kind "
                        f"{source['kind'] if source else 'unknown'}, "
                        f"derived kind "
                        f"{derived['kind'] if derived else 'unknown'}."
                    ),
                }
            },
        },
        "inputs": [{"namespace": namespace, "name": source_id}],
        "outputs": [{"namespace": namespace, "name": derived_id}],
        "producer": producer,
        "schemaURL": SCHEMA_URL,
    }


def export_events(graph, namespace):
    """Every lineage edge as an OpenLineage event, sorted for stable output."""
    return [
        edge_to_event(graph, source_id, derived_id, relation, namespace)
        for source_id, derived_id, relation in graph.edges()
    ]


def export_json(graph, namespace):
    """The full export as a JSON string (one event per line)."""
    return "\n".join(json.dumps(e, sort_keys=True) for e in export_events(graph, namespace))
