"""SDK: the public client data engineers use.

One object, ``DataPlatform``, wraps the lake, the event bus, the
connector registry and pipeline execution — the reusable platform
surface the Franklin Templeton posting describes (frameworks, APIs,
SDKs, shared platform services). ``query`` is a small Athena-style
filter over a lake dataset; it is not a SQL engine.
"""
from __future__ import annotations

import os
from typing import Any, Callable, Dict, List, Optional

from .connectors import ApiConnector, ConnectorRegistry, FileConnector
from .events import EventBus
from .lake import DataLake
from .pipeline import Pipeline, load_pipeline
from .transforms import register as register_transform


class DataPlatform:
    """Reusable data-platform SDK backed by a local lake + event bus."""

    def __init__(self, lake_root: str, event_log: Optional[str] = None):
        self.lake_root = lake_root
        self.lake = DataLake(lake_root)
        self.bus = EventBus(log_path=event_log or os.path.join(lake_root, "events.jsonl"))
        self.connectors = ConnectorRegistry()
        self.pipelines: Dict[str, Pipeline] = {}

    # -- sources --------------------------------------------------------
    def register_file_source(self, name: str, path: str,
                             fmt: str | None = None) -> None:
        self.connectors.register(name, lambda: FileConnector(path, fmt))

    def register_api_source(self, name: str,
                            fetch: Callable[[int, int], List[Dict[str, Any]]],
                            page_size: int = 100) -> None:
        self.connectors.register(name, lambda: ApiConnector(fetch, page_size))

    # -- pipelines ------------------------------------------------------
    def define_pipeline(self, config: Dict[str, Any]) -> Pipeline:
        pipeline = load_pipeline(config, self.lake, self.connectors, self.bus)
        self.pipelines[pipeline.name] = pipeline
        return pipeline

    def run_pipeline(self, name: str,
                     partition: Optional[str] = None) -> Dict[str, Any]:
        if name not in self.pipelines:
            raise KeyError(f"unknown pipeline: {name}")
        return self.pipelines[name].run(partition=partition)

    # -- data -----------------------------------------------------------
    def ingest(self, dataset: str, records: List[Dict[str, Any]],
               zone: str = "bronze",
               partition: Optional[str] = None) -> Dict[str, Any]:
        return self.lake.write(zone, dataset, records, partition=partition)

    def query(self, dataset: str, zone: str = "silver",
              where: Optional[Dict[str, Any]] = None,
              limit: Optional[int] = None) -> List[Dict[str, Any]]:
        """Equality-filtered read over a lake dataset (Athena-style)."""
        records = self.lake.read(zone, dataset)
        if where:
            records = [r for r in records
                       if all(r.get(k) == v for k, v in where.items())]
        if limit is not None:
            records = records[:limit]
        return records

    def list_datasets(self, zone: Optional[str] = None) -> List[Dict[str, Any]]:
        return self.lake.list_datasets(zone)

    def events(self, topic: Optional[str] = None) -> List[Dict[str, Any]]:
        return self.bus.replay(topic)


__all__ = ["DataPlatform", "register_transform"]
