"""Instrumentation and usage readout for the console dashboard.

Aggregates completed runs into the numbers a product team watches: how much
work the agent did, how often it finished, how long it took, and what it
cost — overall and per task.
"""

from __future__ import annotations


def usage_readout(tasks: list) -> dict:
    """Build the usage readout for a list of completed tasks."""
    total_steps = sum(len(t["steps"]) for t in tasks)
    done = [t for t in tasks if t["status"] == "done"]
    return {
        "tasks_run": len(tasks),
        "tasks_completed": len(done),
        "success_rate": round(len(done) / len(tasks), 3) if tasks else 0.0,
        "total_steps": total_steps,
        "total_latency_s": round(sum(t["total_latency_s"] for t in tasks), 2),
        "avg_latency_per_task_s": round(
            sum(t["total_latency_s"] for t in tasks) / len(tasks), 2
        ) if tasks else 0.0,
        "total_tokens": sum(t["total_tokens"] for t in tasks),
        "total_cost_usd": round(sum(t["cost_usd"] for t in tasks), 4),
        "per_task": [
            {
                "task_id": t["task_id"],
                "template": t["template"],
                "status": t["status"],
                "steps": len(t["steps"]),
                "latency_s": t["total_latency_s"],
                "cost_usd": t["cost_usd"],
            }
            for t in tasks
        ],
    }
