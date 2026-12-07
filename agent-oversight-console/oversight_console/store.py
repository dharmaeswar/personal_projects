"""JSON-backed store for completed agent tasks."""

from __future__ import annotations

import json
import os


class TaskStore:
    """A small JSON file store: add tasks, list them, fetch one by id."""

    def __init__(self, path: str):
        self.path = path
        self._tasks = []
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                self._tasks = json.load(f)

    def add(self, task: dict) -> None:
        self._tasks.append(task)
        self.save()

    def add_many(self, tasks: list) -> None:
        self._tasks.extend(tasks)
        self.save()

    def all(self) -> list:
        return list(self._tasks)

    def get(self, task_id: str):
        for task in self._tasks:
            if task["task_id"] == task_id:
                return task
        return None

    def save(self) -> None:
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self._tasks, f, indent=2)
