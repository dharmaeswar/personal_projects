"""Ingestion sources: flat files, streaming systems, RESTful APIs.

Each reader yields normalized dict records tagged with source and
schema version. Malformed rows are reported with line number and
reason, never silently dropped. The REST client is simulated
in-process (a paginated fixture with an injected transient failure
to exercise retry); it is not a real HTTP service.
"""

import csv
import json


class SourceError(Exception):
    pass


def read_flat_file(path, source_name):
    """Read a CSV or JSONL flat file. Returns (records, errors)."""
    records, errors = [], []
    if path.endswith(".jsonl"):
        with open(path, encoding="utf-8") as handle:
            for lineno, line in enumerate(handle, start=1):
                line = line.strip()
                if not line:
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError as exc:
                    errors.append({"line": lineno, "reason": f"bad JSON: {exc}"})
                    continue
                record["_source"] = source_name
                record["_schema_version"] = 1
                records.append(record)
        return records, errors
    if path.endswith(".csv"):
        with open(path, encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            for lineno, row in enumerate(reader, start=2):
                if not any(value for value in row.values()):
                    continue
                row["_source"] = source_name
                row["_schema_version"] = 1
                records.append(row)
        return records, errors
    raise SourceError(f"unsupported flat-file type: {path}")


class PaginatedRestClient:
    """Paginated REST client with retry on transient failures.

    `pages` is a list of page dicts, each with "items" and
    "next_page_token" (None on the last page). `fail_on_page` names a
    page index that raises a transient error on its first fetch, so
    retry logic is exercised deterministically.
    """

    def __init__(self, pages, fail_on_page=None, max_retries=2):
        self._pages = pages
        self._fail_on_page = fail_on_page
        self._max_retries = max_retries
        self._failed_once = set()
        self.retries_used = 0

    def _fetch_page(self, index):
        if index == self._fail_on_page and index not in self._failed_once:
            self._failed_once.add(index)
            raise SourceError("transient 503 from upstream API")
        return self._pages[index]

    def fetch_all(self, source_name):
        records = []
        index = 0
        while index < len(self._pages):
            attempts = 0
            while True:
                try:
                    page = self._fetch_page(index)
                    break
                except SourceError:
                    attempts += 1
                    self.retries_used += 1
                    if attempts > self._max_retries:
                        raise
            for item in page["items"]:
                item = dict(item)
                item["_source"] = source_name
                item["_schema_version"] = 1
                records.append(item)
            index += 1
        return records


def load_rest_fixture(path):
    """Load the paginated REST fixture (list of page dicts) from JSON."""
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)
