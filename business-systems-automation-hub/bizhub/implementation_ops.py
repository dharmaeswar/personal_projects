"""Internal implementation-ops tooling (Built Technologies SWE I update, Dec 21 2026).

Synthetic, offline model of the operational nervous system an implementation
team needs: onboarding workflow automation with guarded stage transitions,
time-to-value / SLA metrics, idempotent API-integration sync with retry and
dead-letter handling, adoption + manual-hours-saved measurement, and an
allow-listed agent-tool gate (LLM/MCP-style) where write tools need human
approval. No Built system, customer, lender, or construction-finance data is
involved or claimed; every record here is synthetic and local.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

STAGES = ("INTAKE", "CONFIGURE", "INTEGRATE", "TRAIN", "LIVE")
# Allowed forward moves; LIVE is terminal, BLOCKED can resume to prior stage.
_NEXT = {STAGES[i]: STAGES[i + 1] for i in range(len(STAGES) - 1)}


class OpsError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class Onboarding:
    id: int
    customer: str
    owner: str
    stage: str = "INTAKE"
    blocked_from: str | None = None
    created_at: datetime = field(default_factory=_now)
    stage_entered_at: datetime = field(default_factory=_now)
    live_at: datetime | None = None
    target_days: float = 30.0
    manual_minutes_per_task: float = 45.0
    automated_tasks: int = 0
    tool_users: set = field(default_factory=set)
    history: list = field(default_factory=list)


class ImplementationOps:
    """Workflow automation + time-to-value metrics for an implementation team."""

    def __init__(self, clock=_now):
        self._clock = clock
        self._items: dict[int, Onboarding] = {}
        self._next_id = 1
        self._sync_keys: dict[str, dict] = {}
        self.dead_letters: list[dict] = []

    # --- workflow ---------------------------------------------------------
    def create(self, customer: str, owner: str, target_days: float = 30.0,
               manual_minutes_per_task: float = 45.0) -> dict:
        if not customer.strip() or not owner.strip():
            raise OpsError(422, "customer and owner are required")
        if target_days <= 0 or manual_minutes_per_task < 0:
            raise OpsError(422, "target_days must be > 0, manual minutes >= 0")
        now = self._clock()
        ob = Onboarding(self._next_id, customer.strip(), owner.strip(),
                        created_at=now, stage_entered_at=now,
                        target_days=float(target_days),
                        manual_minutes_per_task=float(manual_minutes_per_task))
        ob.history.append({"action": "create", "stage": ob.stage, "at": now.isoformat()})
        self._items[ob.id] = ob
        self._next_id += 1
        return self._view(ob)

    def _get(self, oid: int) -> Onboarding:
        if oid not in self._items:
            raise OpsError(404, f"onboarding {oid} not found")
        return self._items[oid]

    def advance(self, oid: int, to_stage: str | None = None) -> dict:
        ob = self._get(oid)
        if ob.stage == "LIVE":
            raise OpsError(409, "already LIVE")
        if ob.stage == "BLOCKED":
            raise OpsError(409, "blocked; resume before advancing")
        expected = _NEXT[ob.stage]
        target = to_stage or expected
        if target != expected:
            raise OpsError(409, f"cannot move {ob.stage} -> {target}; next is {expected}")
        now = self._clock()
        ob.stage, ob.stage_entered_at = target, now
        if target == "LIVE":
            ob.live_at = now
        ob.history.append({"action": "advance", "stage": target, "at": now.isoformat()})
        return self._view(ob)

    def block(self, oid: int, reason: str) -> dict:
        ob = self._get(oid)
        if ob.stage in ("LIVE", "BLOCKED"):
            raise OpsError(409, f"cannot block from {ob.stage}")
        if not reason.strip():
            raise OpsError(422, "block reason is required")
        ob.blocked_from, ob.stage = ob.stage, "BLOCKED"
        ob.history.append({"action": "block", "reason": reason.strip(),
                           "at": self._clock().isoformat()})
        return self._view(ob)

    def resume(self, oid: int) -> dict:
        ob = self._get(oid)
        if ob.stage != "BLOCKED":
            raise OpsError(409, "not blocked")
        ob.stage, ob.blocked_from = ob.blocked_from, None
        ob.stage_entered_at = self._clock()
        ob.history.append({"action": "resume", "stage": ob.stage,
                           "at": ob.stage_entered_at.isoformat()})
        return self._view(ob)

    # --- automation / adoption measurement --------------------------------
    def record_automated_task(self, oid: int, user: str, count: int = 1) -> dict:
        ob = self._get(oid)
        if count <= 0 or not user.strip():
            raise OpsError(422, "count must be > 0 and user is required")
        ob.automated_tasks += count
        ob.tool_users.add(user.strip())
        return self._view(ob)

    def metrics(self) -> dict:
        now = self._clock()
        live = [o for o in self._items.values() if o.live_at]
        ttv = [(o.live_at - o.created_at).total_seconds() / 86400 for o in live]
        at_risk = [o.id for o in self._items.values()
                   if not o.live_at
                   and (now - o.created_at) > timedelta(days=o.target_days)]
        hours_saved = sum(o.automated_tasks * o.manual_minutes_per_task
                          for o in self._items.values()) / 60.0
        users = set().union(*(o.tool_users for o in self._items.values())) \
            if self._items else set()
        return {
            "total": len(self._items),
            "live": len(live),
            "blocked": sum(1 for o in self._items.values() if o.stage == "BLOCKED"),
            "avg_time_to_value_days": round(sum(ttv) / len(ttv), 2) if ttv else None,
            "on_target_rate": (round(sum(1 for o, d in zip(live, ttv)
                                         if d <= o.target_days) / len(live), 3)
                               if live else None),
            "at_risk_ids": sorted(at_risk),
            "automated_tasks": sum(o.automated_tasks for o in self._items.values()),
            "manual_hours_saved": round(hours_saved, 2),
            "active_tool_users": len(users),
            "dead_letters": len(self.dead_letters),
        }

    # --- API integration sync ---------------------------------------------
    def sync_external(self, oid: int, idempotency_key: str, payload: dict,
                      transport, max_attempts: int = 3) -> dict:
        """Push one record through an injected transport callable.

        Idempotent on the key (replays return the stored result), retries
        transient failures, and dead-letters after max_attempts instead of
        silently dropping the record.
        """
        self._get(oid)
        if not idempotency_key.strip():
            raise OpsError(422, "idempotency_key is required")
        if idempotency_key in self._sync_keys:
            return {**self._sync_keys[idempotency_key], "replayed": True}
        last_error = None
        for attempt in range(1, max_attempts + 1):
            try:
                response = transport(payload)
            except Exception as exc:  # transient integration failure
                last_error = str(exc)
                continue
            result = {"onboarding_id": oid, "status": "synced",
                      "attempts": attempt, "response": response, "replayed": False}
            self._sync_keys[idempotency_key] = result
            return result
        entry = {"onboarding_id": oid, "key": idempotency_key,
                 "payload": payload, "error": last_error, "attempts": max_attempts}
        self.dead_letters.append(entry)
        result = {"onboarding_id": oid, "status": "dead_lettered",
                  "attempts": max_attempts, "error": last_error, "replayed": False}
        self._sync_keys[idempotency_key] = result
        return result

    def _view(self, ob: Onboarding) -> dict:
        return {"id": ob.id, "customer": ob.customer, "owner": ob.owner,
                "stage": ob.stage, "target_days": ob.target_days,
                "automated_tasks": ob.automated_tasks,
                "manual_hours_saved": round(
                    ob.automated_tasks * ob.manual_minutes_per_task / 60.0, 2),
                "time_to_value_days": (
                    round((ob.live_at - ob.created_at).total_seconds() / 86400, 2)
                    if ob.live_at else None),
                "history": list(ob.history)}


# --- agent-tool gate (LLM / MCP-style internal tools) ----------------------
READ_TOOLS = {"search_onboardings", "get_metrics", "summarize_blockers"}
WRITE_TOOLS = {"advance_stage", "create_onboarding", "sync_external"}


def authorize_tool_call(tool: str, approved: bool = False) -> dict:
    """Allow-list gate: reads run freely, writes need explicit human approval,
    anything unlisted is denied by default."""
    if tool in READ_TOOLS:
        return {"tool": tool, "allowed": True, "reason": "read tool"}
    if tool in WRITE_TOOLS:
        if approved:
            return {"tool": tool, "allowed": True, "reason": "write approved"}
        return {"tool": tool, "allowed": False,
                "reason": "write tool needs human approval"}
    return {"tool": tool, "allowed": False, "reason": "tool not allow-listed"}


if __name__ == "__main__":
    ops = ImplementationOps()
    a = ops.create("Synthetic Lender A", "impl-lead", target_days=30)
    for _ in range(4):
        ops.advance(a["id"])
    ops.record_automated_task(a["id"], "teammate-1", count=20)
    print(ops.sync_external(a["id"], "sync-1", {"stage": "LIVE"},
                            lambda p: {"ok": True, **p}))
    print(ops.metrics())
    print(authorize_tool_call("advance_stage"))
