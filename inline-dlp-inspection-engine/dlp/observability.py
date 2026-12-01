"""Structured audit logging (JSON lines, Elasticsearch-style fields).

Every inspection writes one audit record: request id, direction, path,
classification, action, and the rule that fired. Raw findings are never
logged — only masked values and counts — so the log itself holds no
sensitive data.
"""

from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime, timezone


class AuditLog:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.records: list[dict] = []

    def log(self, event: str, **fields) -> str:
        audit_id = str(uuid.uuid4())[:8]
        record = {
            "@timestamp": datetime.now(timezone.utc).isoformat(),
            "service": "dlp-inspection-engine",
            "event": event,
            "audit_id": audit_id,
            **fields,
        }
        with self._lock:
            self.records.append(record)
        print(json.dumps(record), flush=True)
        return audit_id

    def for_request(self, request_id: str) -> list[dict]:
        with self._lock:
            return [r for r in self.records
                    if r.get("request_id") == request_id]
