"""Data Lake: bronze / silver / gold zones with a catalog and lineage.

Local stand-in for S3 + Glue catalog + Lake Formation: zone directories
hold JSONL partitions, a manifest records every write (version, rows,
source, timestamp), and a lineage log records which pipeline run
produced each dataset version. Nothing here calls AWS.
"""
from __future__ import annotations

import json
import os
import time
from typing import Any, Dict, List, Optional

ZONES = ("bronze", "silver", "gold")


class LakeError(Exception):
    """Raised for invalid zones, datasets or lake operations."""


class DataLake:
    def __init__(self, root: str):
        self.root = root
        os.makedirs(root, exist_ok=True)
        for zone in ZONES:
            os.makedirs(os.path.join(root, zone), exist_ok=True)
        self._manifest_path = os.path.join(root, "_manifest.json")
        self._lineage_path = os.path.join(root, "_lineage.jsonl")

    # -- writes ---------------------------------------------------------
    def write(self, zone: str, dataset: str, records: List[Dict[str, Any]],
              partition: Optional[str] = None,
              run_id: Optional[str] = None) -> Dict[str, Any]:
        if zone not in ZONES:
            raise LakeError(f"unknown zone: {zone}")
        if not dataset or "/" in dataset or ".." in dataset:
            raise LakeError(f"invalid dataset name: {dataset!r}")
        part = partition or "default"
        directory = os.path.join(self.root, zone, dataset, f"partition={part}")
        os.makedirs(directory, exist_ok=True)
        manifest = self._load_manifest()
        key = f"{zone}/{dataset}"
        version = manifest.get(key, {}).get("version", 0) + 1
        path = os.path.join(directory, f"part-{version:05d}.jsonl")
        with open(path, "w", encoding="utf-8") as fh:
            for record in records:
                fh.write(json.dumps(record, sort_keys=True) + "\n")
        entry = {
            "zone": zone,
            "dataset": dataset,
            "partition": part,
            "version": version,
            "rows": len(records),
            "path": os.path.relpath(path, self.root),
            "written_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "run_id": run_id,
        }
        manifest[key] = entry
        self._save_manifest(manifest)
        if run_id:
            self._append_lineage({"run_id": run_id, **entry})
        return entry

    # -- reads ----------------------------------------------------------
    def read(self, zone: str, dataset: str,
             partition: Optional[str] = None) -> List[Dict[str, Any]]:
        if zone not in ZONES:
            raise LakeError(f"unknown zone: {zone}")
        base = os.path.join(self.root, zone, dataset)
        if not os.path.isdir(base):
            return []
        records: List[Dict[str, Any]] = []
        for dirpath, _dirs, files in os.walk(base):
            if partition and f"partition={partition}" not in dirpath:
                continue
            for name in sorted(files):
                if not name.endswith(".jsonl"):
                    continue
                with open(os.path.join(dirpath, name), encoding="utf-8") as fh:
                    for line in fh:
                        line = line.strip()
                        if line:
                            records.append(json.loads(line))
        return records

    def list_datasets(self, zone: Optional[str] = None) -> List[Dict[str, Any]]:
        manifest = self._load_manifest()
        return [entry for entry in manifest.values()
                if zone is None or entry["zone"] == zone]

    def lineage(self, dataset: Optional[str] = None) -> List[Dict[str, Any]]:
        entries: List[Dict[str, Any]] = []
        if not os.path.exists(self._lineage_path):
            return entries
        with open(self._lineage_path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                entry = json.loads(line)
                if dataset is None or entry.get("dataset") == dataset:
                    entries.append(entry)
        return entries

    # -- manifest -------------------------------------------------------
    def _load_manifest(self) -> Dict[str, Any]:
        if not os.path.exists(self._manifest_path):
            return {}
        with open(self._manifest_path, encoding="utf-8") as fh:
            return json.load(fh)

    def _save_manifest(self, manifest: Dict[str, Any]) -> None:
        with open(self._manifest_path, "w", encoding="utf-8") as fh:
            json.dump(manifest, fh, indent=2, sort_keys=True)

    def _append_lineage(self, entry: Dict[str, Any]) -> None:
        with open(self._lineage_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, sort_keys=True) + "\n")
