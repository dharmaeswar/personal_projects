"""Metadata platform service: the boundary other teams build on.

One service object owns the template registry, the catalog, the lineage
graph, the event log, and the discovery index, so a caller never has to
keep four stores in sync: applying metadata writes the instance, logs
the event, and updates the index in one call. Every operation records
latency and error counts, and ``health()`` exposes them for on-call:
per-operation calls, errors, average latency, and the dead-letter count.
"""
from __future__ import annotations

import time

from .catalog import MetadataCatalog
from .events import MetadataEventLog
from .lineage import LineageGraph
from .schemas import TemplateRegistry
from .search import DiscoveryIndex


class MetadataPlatformService:
    def __init__(self):
        self.registry = TemplateRegistry()
        self.catalog = MetadataCatalog(self.registry)
        self.lineage = LineageGraph()
        self.events = MetadataEventLog()
        self.index = DiscoveryIndex()
        self._counters = {}

    def _record(self, operation, ok, started):
        entry = self._counters.setdefault(
            operation, {"calls": 0, "errors": 0, "total_ms": 0.0}
        )
        entry["calls"] += 1
        if not ok:
            entry["errors"] += 1
        entry["total_ms"] += (time.perf_counter() - started) * 1000.0

    def define_template(self, name, fields):
        started = time.perf_counter()
        try:
            template = self.registry.define(name, fields)
        except Exception:
            self._record("define_template", False, started)
            raise
        self._record("define_template", True, started)
        self.events.append(
            f"evt-template-{name}-v{template.version}",
            f"template:{name}",
            "template_created",
            {"name": name, "version": template.version},
        )
        return template

    def apply_metadata(self, object_id, template_name, values, owner="",
                       template_version=None):
        started = time.perf_counter()
        try:
            instance = self.catalog.apply(
                object_id, template_name, values, template_version
            )
        except Exception:
            self._record("apply_metadata", False, started)
            raise
        kind = (
            "instance_applied" if instance.version == 1 else "instance_updated"
        )
        self.events.append(
            f"evt-{object_id}-{template_name}-v{instance.version}",
            f"object:{object_id}",
            kind,
            {"template": template_name, "version": instance.version},
        )
        self.index.index_instance(instance, owner=owner)
        self._record("apply_metadata", True, started)
        return instance

    def add_lineage(self, source_id, derived_id, relation="derived_from",
                    source_kind="file", derived_kind="file"):
        started = time.perf_counter()
        try:
            for node_id, kind in ((source_id, source_kind),
                                  (derived_id, derived_kind)):
                if self.lineage.node(node_id) is None:
                    self.lineage.add_node(node_id, kind)
            self.lineage.add_edge(source_id, derived_id, relation)
        except Exception:
            self._record("add_lineage", False, started)
            raise
        self.events.append(
            f"evt-lineage-{source_id}-{derived_id}",
            f"object:{derived_id}",
            "lineage_added",
            {"source": source_id, "relation": relation},
        )
        self._record("add_lineage", True, started)

    def search(self, query="", **filters):
        started = time.perf_counter()
        try:
            results = self.index.search(query, **filters)
        except Exception:
            self._record("search", False, started)
            raise
        self._record("search", True, started)
        return results

    def health(self):
        ops = {}
        for name, entry in sorted(self._counters.items()):
            ops[name] = {
                "calls": entry["calls"],
                "errors": entry["errors"],
                "avg_ms": round(
                    entry["total_ms"] / entry["calls"], 3
                ) if entry["calls"] else 0.0,
            }
        return {
            "templates": len(self.registry.list_templates()),
            "instances": len(self.catalog.all_instances()),
            "lineage_nodes": len(self.lineage.nodes()),
            "lineage_edges": self.lineage.edge_count(),
            "events": len(self.events.all_events()),
            "dead_letters": len(self.events.dead_letters()),
            "indexed": self.index.count(),
            "operations": ops,
        }
