"""JSONL run log: every agent run is appended for replay and audit."""

import json
import os


def log_run(path, result):
    entry = {
        "run_id": result["run_id"],
        "question": result["question"],
        "grounded": result["grounded"],
        "needs_approval": result["needs_approval"],
        "citations": result["citations"],
        "tool_calls": [c["tool"] for c in result["tool_calls"]],
    }
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry) + "\n")
    return entry


def read_runs(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]
