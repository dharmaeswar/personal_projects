"""Source connectors: read raw records from files or paginated APIs.

Mirrors the ingestion side of an AWS data platform (S3 objects, Glue
crawlers, API extracts). Connectors only read; they never clean data.
"""
from __future__ import annotations

import csv
import json
import os
from typing import Any, Callable, Dict, Iterable, Iterator, List


class ConnectorError(Exception):
    """Raised when a source cannot be read."""


class FileConnector:
    """Read records from a CSV or JSON-lines file on local disk.

    In the AWS mapping this is an S3 object read: one file, one format,
    one schema per read. Bad rows are reported, not silently dropped.
    """

    def __init__(self, path: str, fmt: str | None = None):
        self.path = path
        self.fmt = fmt or ("csv" if path.endswith(".csv") else "jsonl")
        if self.fmt not in ("csv", "jsonl"):
            raise ConnectorError(f"unsupported format: {self.fmt}")
        self.rows_read = 0
        self.rows_failed = 0
        self.errors: List[str] = []

    def read(self) -> Iterator[Dict[str, Any]]:
        if not os.path.exists(self.path):
            raise ConnectorError(f"source file not found: {self.path}")
        if self.fmt == "csv":
            yield from self._read_csv()
        else:
            yield from self._read_jsonl()

    def _read_csv(self) -> Iterator[Dict[str, Any]]:
        with open(self.path, newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            for lineno, row in enumerate(reader, start=2):
                self.rows_read += 1
                if row is None or all(v in (None, "") for v in row.values()):
                    self.rows_failed += 1
                    self.errors.append(f"line {lineno}: empty row")
                    continue
                yield {k: v for k, v in row.items() if k is not None}

    def _read_jsonl(self) -> Iterator[Dict[str, Any]]:
        with open(self.path, encoding="utf-8") as fh:
            for lineno, line in enumerate(fh, start=1):
                line = line.strip()
                if not line:
                    continue
                self.rows_read += 1
                try:
                    record = json.loads(line)
                except json.JSONDecodeError as exc:
                    self.rows_failed += 1
                    self.errors.append(f"line {lineno}: {exc}")
                    continue
                if not isinstance(record, dict):
                    self.rows_failed += 1
                    self.errors.append(f"line {lineno}: not an object")
                    continue
                yield record


class ApiConnector:
    """Read records from a paginated callable, e.g. a vendor REST API.

    ``fetch(page, page_size)`` returns a list of records; an empty list
    ends pagination. Transient failures are surfaced to the caller so
    the pipeline retry policy can act on them.
    """

    def __init__(self, fetch: Callable[[int, int], List[Dict[str, Any]]],
                 page_size: int = 100):
        if page_size < 1:
            raise ConnectorError("page_size must be >= 1")
        self.fetch = fetch
        self.page_size = page_size
        self.pages_read = 0
        self.rows_read = 0

    def read(self) -> Iterator[Dict[str, Any]]:
        page = 0
        while True:
            batch = self.fetch(page, self.page_size)
            if not isinstance(batch, list):
                raise ConnectorError("fetch must return a list")
            self.pages_read += 1
            if not batch:
                return
            for record in batch:
                self.rows_read += 1
                yield record
            page += 1


class ConnectorRegistry:
    """Name -> connector factory, so pipeline configs refer to sources by name."""

    def __init__(self):
        self._factories: Dict[str, Callable[[], Any]] = {}

    def register(self, name: str, factory: Callable[[], Any]) -> None:
        if name in self._factories:
            raise ConnectorError(f"connector already registered: {name}")
        self._factories[name] = factory

    def get(self, name: str):
        try:
            return self._factories[name]()
        except KeyError:
            raise ConnectorError(f"unknown connector: {name}") from None

    def names(self) -> List[str]:
        return sorted(self._factories)
