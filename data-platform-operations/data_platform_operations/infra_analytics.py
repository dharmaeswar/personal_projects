"""Infrastructure-operations analytics (CIAT-style patterns).

Added Dec 22, 2026 for Amazon Systems Development Engineer I,
CIAT (10634707) packaging: analytics over data-center infrastructure
operations -- rack install / decommission / repair events, capacity
and logistics rollups by site, and a Production-Control-style
versioned plan store with overrides, approvals, a change log, and a
published schedule.

All data is synthetic and local. This module mirrors the *patterns*
only (event ingestion with validation gates, site rollups, versioned
planning); it does not call AWS, Redshift, QuickSight, Airflow, CDK,
or IAM, and claims no production experience with them. Standard
library only, so every gate and rollup is testable offline.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field

EVENT_TYPES = ("install", "decom", "repair")


# ---------------------------------------------------------------- event ingestion

@dataclass
class RackEvent:
    """One synthetic rack lifecycle event.

    ``event_ts`` / ``received_ts`` are epoch minutes (synthetic clock),
    so staleness checks are deterministic in tests. ``capacity_units``
    is the rack's capacity contribution (install adds, decom removes,
    repair leaves it unchanged).
    """

    event_id: str
    site: str
    rack_id: str
    event_type: str  # install | decom | repair
    event_ts: int
    received_ts: int
    capacity_units: float = 1.0


def ingest_events(
    events: list[RackEvent],
    *,
    now_ts: int,
    stale_after_minutes: int = 24 * 60,
    seen_event_ids: set[str] | None = None,
) -> dict:
    """Ingest rack events through completeness / duplicate / stale gates.

    An event is quarantined (never silently dropped, never released
    downstream) when it is incomplete (missing id/site/rack, unknown
    event type, non-positive capacity on install/decom, received
    before it happened), a duplicate (same ``event_id`` already seen
    in this batch or in ``seen_event_ids`` from an earlier batch --
    re-delivery is idempotent), or stale (event older than
    ``stale_after_minutes`` at ingest time, or timestamped in the
    future). Accepted events keep input order.
    """
    if stale_after_minutes < 0:
        raise ValueError("stale_after_minutes must be >= 0")
    seen = set(seen_event_ids or ())
    accepted: list[RackEvent] = []
    quarantined: list[dict] = []

    for ev in events:
        reasons: list[str] = []
        # Completeness gate.
        if not ev.event_id:
            reasons.append("missing event_id")
        if not ev.site:
            reasons.append("missing site")
        if not ev.rack_id:
            reasons.append("missing rack_id")
        if ev.event_type not in EVENT_TYPES:
            reasons.append(f"unknown event_type {ev.event_type!r}")
        if ev.event_type in ("install", "decom") and ev.capacity_units <= 0:
            reasons.append("capacity_units must be positive for install/decom")
        if ev.received_ts < ev.event_ts:
            reasons.append("received before event occurred")
        # Duplicate gate (only meaningful with an id).
        if ev.event_id and ev.event_id in seen:
            reasons.append("duplicate event_id")
        # Stale / future gate.
        if ev.event_ts > now_ts:
            reasons.append("event timestamp in the future")
        elif now_ts - ev.event_ts > stale_after_minutes:
            reasons.append(
                f"stale event: {now_ts - ev.event_ts} min old "
                f"(limit {stale_after_minutes})"
            )
        if reasons:
            quarantined.append({"event_id": ev.event_id, "reasons": reasons})
        else:
            accepted.append(ev)
            seen.add(ev.event_id)

    return {
        "accepted": accepted,
        "quarantined": quarantined,
        "accepted_count": len(accepted),
        "quarantined_count": len(quarantined),
        "seen_event_ids": seen,
    }


# ---------------------------------------------------------------- capacity / logistics rollups

def capacity_rollup(
    events: list[RackEvent],
    *,
    site_capacity: dict[str, float] | None = None,
) -> dict[str, dict]:
    """Per-site capacity and logistics rollup over accepted events.

    For each site: install / decom / repair counts, net rack change
    (installs - decommission), net capacity change in units, repair
    share of all events, and -- when ``site_capacity`` (total units
    the site can hold) is supplied -- utilization of the net change
    against that capacity. Sites appear only if they have events;
    an empty input returns an empty rollup, never invented zeros
    for unknown sites.
    """
    rollup: dict[str, dict] = {}
    for ev in events:
        site = rollup.setdefault(ev.site, {
            "installs": 0, "decoms": 0, "repairs": 0,
            "net_racks": 0, "net_capacity_units": 0.0,
        })
        if ev.event_type == "install":
            site["installs"] += 1
            site["net_racks"] += 1
            site["net_capacity_units"] += ev.capacity_units
        elif ev.event_type == "decom":
            site["decoms"] += 1
            site["net_racks"] -= 1
            site["net_capacity_units"] -= ev.capacity_units
        elif ev.event_type == "repair":
            site["repairs"] += 1
    for name, site in rollup.items():
        total = site["installs"] + site["decoms"] + site["repairs"]
        site["total_events"] = total
        site["repair_share"] = round(site["repairs"] / total, 4) if total else 0.0
        site["net_capacity_units"] = round(site["net_capacity_units"], 4)
        if site_capacity and name in site_capacity and site_capacity[name] > 0:
            site["utilization_of_site_capacity"] = round(
                site["net_capacity_units"] / site_capacity[name], 4
            )
    return rollup


def logistics_backlog(
    planned: dict[str, int], events: list[RackEvent]
) -> dict[str, dict]:
    """Planned vs completed installs per site (logistics view).

    ``planned`` maps site -> planned install count for the period.
    A site behind plan shows a positive ``remaining``; a site that
    over-delivered shows a negative one rather than being clamped,
    so over-delivery is visible instead of hidden.
    """
    completed: dict[str, int] = {}
    for ev in events:
        if ev.event_type == "install":
            completed[ev.site] = completed.get(ev.site, 0) + 1
    out: dict[str, dict] = {}
    for site in sorted(set(planned) | set(completed)):
        done = completed.get(site, 0)
        plan = planned.get(site, 0)
        out[site] = {
            "planned_installs": plan,
            "completed_installs": done,
            "remaining": plan - done,
            "completion_pct": round(100.0 * done / plan, 1) if plan else None,
        }
    return out


# ---------------------------------------------------------------- versioned plan store

@dataclass
class PlanVersion:
    plan_id: str
    version: int
    entries: list[dict]  # {week, site, installs, decoms, repairs}
    author: str
    reason: str
    status: str = "draft"  # draft | approved | superseded
    approver: str | None = None


@dataclass
class PlanStore:
    """Production-Control-style versioned plan store (in-memory model).

    A plan is a list of weekly entries per site. Every change --
    initial creation or an override -- creates a *new* version; old
    versions are never edited in place. Only an approved version is
    published as the schedule, approving a new version supersedes
    the previously approved one, and every action lands in an
    append-only change log (who, what, why).
    """

    _plans: dict[str, list[PlanVersion]] = field(default_factory=dict)
    _log: list[dict] = field(default_factory=list)

    # -- helpers -----------------------------------------------------
    def _record(self, action: str, plan_id: str, version: int,
                actor: str, reason: str) -> None:
        self._log.append({
            "seq": len(self._log) + 1, "action": action,
            "plan_id": plan_id, "version": version,
            "actor": actor, "reason": reason,
        })

    @staticmethod
    def _validate_entries(entries: list[dict]) -> list[dict]:
        if not entries:
            raise ValueError("plan must have at least one entry")
        clean = []
        for e in entries:
            week, site = e.get("week"), e.get("site")
            if not isinstance(week, int) or week < 1:
                raise ValueError(f"entry week must be a positive int: {e!r}")
            if not site:
                raise ValueError(f"entry missing site: {e!r}")
            row = {"week": week, "site": site}
            for key in ("installs", "decoms", "repairs"):
                value = e.get(key, 0)
                if not isinstance(value, int) or value < 0:
                    raise ValueError(f"entry {key} must be a non-negative int: {e!r}")
                row[key] = value
            clean.append(row)
        return sorted(clean, key=lambda r: (r["week"], r["site"]))

    def _versions(self, plan_id: str) -> list[PlanVersion]:
        if plan_id not in self._plans:
            raise KeyError(f"unknown plan {plan_id!r}")
        return self._plans[plan_id]

    # -- public API --------------------------------------------------
    def create_plan(self, plan_id: str, entries: list[dict], *,
                    author: str, reason: str) -> PlanVersion:
        if plan_id in self._plans:
            raise ValueError(f"plan {plan_id!r} already exists; add an override")
        version = PlanVersion(plan_id, 1, self._validate_entries(entries),
                              author, reason)
        self._plans[plan_id] = [version]
        self._record("create", plan_id, 1, author, reason)
        return copy.deepcopy(version)

    def add_override(self, plan_id: str, override: dict, *,
                     author: str, reason: str) -> PlanVersion:
        """New draft version with one entry's counts overridden.

        ``override`` is {week, site, installs?, decoms?, repairs?}:
        named counts replace the matching entry's counts (a new
        week/site row is appended if none matches). The base is the
        latest version, approved or draft; the override itself
        starts as a draft and changes nothing until approved.
        """
        versions = self._versions(plan_id)
        entries = copy.deepcopy(versions[-1].entries)
        week, site = override.get("week"), override.get("site")
        if not isinstance(week, int) or week < 1 or not site:
            raise ValueError(f"override needs a positive week and a site: {override!r}")
        match = next((r for r in entries
                      if r["week"] == week and r["site"] == site), None)
        if match is None:
            match = {"week": week, "site": site,
                     "installs": 0, "decoms": 0, "repairs": 0}
            entries.append(match)
        for key in ("installs", "decoms", "repairs"):
            if key in override:
                value = override[key]
                if not isinstance(value, int) or value < 0:
                    raise ValueError(f"override {key} must be a non-negative int")
                match[key] = value
        version = PlanVersion(plan_id, versions[-1].version + 1,
                              self._validate_entries(entries), author, reason)
        versions.append(version)
        self._record("override", plan_id, version.version, author, reason)
        return copy.deepcopy(version)

    def approve(self, plan_id: str, version: int, *, approver: str) -> PlanVersion:
        """Approve a draft version; it becomes the published schedule.

        The previously approved version (if any) is marked superseded,
        never deleted, so history stays auditable. Approving an
        already-approved or superseded version is an error.
        """
        versions = self._versions(plan_id)
        target = next((v for v in versions if v.version == version), None)
        if target is None:
            raise KeyError(f"plan {plan_id!r} has no version {version}")
        if target.status != "draft":
            raise ValueError(
                f"version {version} is {target.status}, only drafts can be approved"
            )
        for v in versions:
            if v.status == "approved":
                v.status = "superseded"
        target.status = "approved"
        target.approver = approver
        self._record("approve", plan_id, version, approver,
                     f"approved by {approver}")
        return copy.deepcopy(target)

    def schedule(self, plan_id: str) -> list[dict] | None:
        """Entries of the approved version, or None if none approved yet."""
        approved = [v for v in self._versions(plan_id) if v.status == "approved"]
        if not approved:
            return None
        return copy.deepcopy(approved[-1].entries)

    def versions(self, plan_id: str) -> list[dict]:
        return [
            {"version": v.version, "status": v.status, "author": v.author,
             "approver": v.approver, "reason": v.reason}
            for v in self._versions(plan_id)
        ]

    def diff(self, plan_id: str, from_version: int, to_version: int) -> list[dict]:
        """Entry-level changes between two versions of a plan."""
        versions = {v.version: v for v in self._versions(plan_id)}
        for n in (from_version, to_version):
            if n not in versions:
                raise KeyError(f"plan {plan_id!r} has no version {n}")
        before = {(r["week"], r["site"]): r for r in versions[from_version].entries}
        after = {(r["week"], r["site"]): r for r in versions[to_version].entries}
        changes = []
        for key in sorted(set(before) | set(after)):
            if before.get(key) != after.get(key):
                changes.append({"week": key[0], "site": key[1],
                                "from": before.get(key), "to": after.get(key)})
        return changes

    def change_log(self, plan_id: str | None = None) -> list[dict]:
        """Append-only audit log, optionally filtered to one plan."""
        rows = self._log if plan_id is None else [
            r for r in self._log if r["plan_id"] == plan_id
        ]
        return copy.deepcopy(rows)
