"""Event bus: publish / subscribe / replay for pipeline events.

Local stand-in for EventBridge + Kinesis: topics, subscribers, and a
durable JSONL event log so a run's events can be replayed. Subscribers
run in-process; a failing subscriber never blocks the publisher.
"""
from __future__ import annotations

import json
import os
import time
import uuid
from typing import Any, Callable, Dict, List, Optional


class EventBus:
    def __init__(self, log_path: Optional[str] = None):
        self._subscribers: Dict[str, List[Callable[[Dict[str, Any]], None]]] = {}
        self._events: List[Dict[str, Any]] = []
        self.log_path = log_path
        if log_path:
            os.makedirs(os.path.dirname(os.path.abspath(log_path)), exist_ok=True)

    def subscribe(self, topic: str,
                  handler: Callable[[Dict[str, Any]], None]) -> None:
        self._subscribers.setdefault(topic, []).append(handler)

    def publish(self, topic: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        event = {
            "event_id": str(uuid.uuid4()),
            "topic": topic,
            "published_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "payload": payload,
        }
        self._events.append(event)
        if self.log_path:
            with open(self.log_path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(event, sort_keys=True) + "\n")
        for handler in self._subscribers.get(topic, []):
            try:
                handler(event)
            except Exception:  # noqa: BLE001 - a bad subscriber must not break the bus
                continue
        return event

    def replay(self, topic: Optional[str] = None) -> List[Dict[str, Any]]:
        return [e for e in self._events
                if topic is None or e["topic"] == topic]

    def load_log(self) -> List[Dict[str, Any]]:
        """Reload events persisted to the log file (for a fresh process)."""
        if not self.log_path or not os.path.exists(self.log_path):
            return []
        loaded = []
        with open(self.log_path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    loaded.append(json.loads(line))
        return loaded
