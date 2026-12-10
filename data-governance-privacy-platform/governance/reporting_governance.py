"""Reporting-asset governance: inventory, ownership, certification, lifecycle.

Added Dec 2026 for a CVS Health Data Scientist, DI STARS Reporting
Governance application (R1107414). Mirrors the JD shape: consolidate
reporting-platform metadata from multiple platforms into one governance
repository, track ownership and lifecycle, run certification workflows,
and produce a governance dashboard summary.

Honest limits: all assets are synthetic and seeded in code; the
repository is a local SQLite database, not Snowflake, and there is no
Snowflake Cortex AI / semantic-layer integration here. The tested logic
is the inventory merge, ownership/lifecycle rules, certification state
machine, historical tracking, and dashboard aggregation.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

PLATFORMS = ("Tableau", "Power BI", "Snowflake", "Excel")
LIFECYCLE = ("draft", "active", "deprecated", "retired")
CERT_STATES = ("uncertified", "pending", "certified", "expired")


@dataclass
class ReportingAsset:
    asset_id: str
    name: str
    platform: str
    owner: str = ""
    steward: str = ""
    lifecycle: str = "active"
    certification: str = "uncertified"
    certified_on: str = ""  # ISO date or ""
    last_used: str = ""     # ISO date or ""
    views_30d: int = 0

    def validate(self) -> None:
        if self.platform not in PLATFORMS:
            raise ValueError(f"unknown platform {self.platform!r}")
        if self.lifecycle not in LIFECYCLE:
            raise ValueError(f"unknown lifecycle {self.lifecycle!r}")
        if self.certification not in CERT_STATES:
            raise ValueError(f"unknown certification {self.certification!r}")


def seed_assets() -> list[ReportingAsset]:
    """Synthetic multi-platform inventory (seeded, deterministic)."""
    rows = [
        ("A001", "Stars Measure Summary", "Tableau", "di-stars", "a.steward", "active", "certified", "2026-09-01", "2026-12-08", 412),
        ("A002", "Stars Cut-Point Tracker", "Power BI", "di-stars", "a.steward", "active", "certified", "2026-06-15", "2026-12-07", 388),
        ("A003", "Member Experience Drilldown", "Tableau", "", "", "active", "uncertified", "", "2026-11-20", 96),
        ("A004", "Legacy CAHPS Export", "Excel", "di-legacy", "", "deprecated", "expired", "2025-01-10", "2026-03-02", 4),
        ("A005", "Governance Asset Inventory", "Snowflake", "di-governance", "g.steward", "active", "certified", "2026-11-01", "2026-12-09", 640),
        ("A006", "Ownership Exceptions", "Snowflake", "di-governance", "g.steward", "active", "pending", "", "2026-12-09", 210),
        ("A007", "Draft Stars Forecast", "Power BI", "di-stars", "", "draft", "uncertified", "", "2026-12-01", 12),
        ("A008", "Retired HEDIS Pack 2024", "Tableau", "di-stars", "a.steward", "retired", "expired", "2024-05-01", "2025-02-11", 0),
        ("A009", "Certification Queue", "Snowflake", "", "", "active", "uncertified", "", "2026-12-06", 175),
        ("A010", "Stale Provider Roster", "Excel", "di-ops", "", "active", "certified", "2025-11-01", "2026-05-19", 22),
    ]
    assets = [ReportingAsset(*r) for r in rows]
    for a in assets:
        a.validate()
    return assets


class GovernanceRepository:
    """SQLite governance repository with append-only history."""

    def __init__(self, path: str = ":memory:") -> None:
        self.db = sqlite3.connect(path)
        self.db.executescript(
            """
            CREATE TABLE assets(asset_id TEXT PRIMARY KEY, name TEXT, platform TEXT,
              owner TEXT, steward TEXT, lifecycle TEXT, certification TEXT,
              certified_on TEXT, last_used TEXT, views_30d INTEGER);
            CREATE TABLE history(id INTEGER PRIMARY KEY AUTOINCREMENT,
              asset_id TEXT, event TEXT, detail TEXT, on_date TEXT);
            """
        )

    def load(self, assets: list[ReportingAsset], on: str) -> int:
        """Merge platform inventories; duplicate ids update, never duplicate."""
        for a in assets:
            a.validate()
            self.db.execute(
                "INSERT INTO assets VALUES (?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(asset_id) DO UPDATE SET name=excluded.name,"
                "platform=excluded.platform,owner=excluded.owner,"
                "steward=excluded.steward,lifecycle=excluded.lifecycle,"
                "certification=excluded.certification,"
                "certified_on=excluded.certified_on,last_used=excluded.last_used,"
                "views_30d=excluded.views_30d",
                (a.asset_id, a.name, a.platform, a.owner, a.steward, a.lifecycle,
                 a.certification, a.certified_on, a.last_used, a.views_30d),
            )
            self._log(a.asset_id, "inventoried", a.platform, on)
        self.db.commit()
        return self.db.execute("SELECT COUNT(*) FROM assets").fetchone()[0]

    def _log(self, asset_id: str, event: str, detail: str, on: str) -> None:
        self.db.execute("INSERT INTO history(asset_id,event,detail,on_date) VALUES (?,?,?,?)",
                        (asset_id, event, detail, on))

    def assign_owner(self, asset_id: str, owner: str, steward: str, on: str) -> None:
        if not owner.strip():
            raise ValueError("owner must be non-empty")
        cur = self.db.execute("UPDATE assets SET owner=?,steward=? WHERE asset_id=?",
                              (owner, steward, asset_id))
        if cur.rowcount == 0:
            raise KeyError(asset_id)
        self._log(asset_id, "owner_assigned", owner, on)
        self.db.commit()

    def certify(self, asset_id: str, on: str) -> None:
        """Certification workflow: owner+steward required, retired assets barred."""
        row = self.db.execute(
            "SELECT owner,steward,lifecycle FROM assets WHERE asset_id=?", (asset_id,)
        ).fetchone()
        if row is None:
            raise KeyError(asset_id)
        owner, steward, lifecycle = row
        if lifecycle == "retired":
            raise ValueError("retired assets cannot be certified")
        if not owner or not steward:
            raise ValueError("certification requires an owner and a steward")
        self.db.execute(
            "UPDATE assets SET certification='certified',certified_on=? WHERE asset_id=?",
            (on, asset_id))
        self._log(asset_id, "certified", on, on)
        self.db.commit()

    def expire_stale_certifications(self, as_of: str, max_age_days: int = 365) -> list[str]:
        cutoff = date.fromisoformat(as_of).toordinal() - max_age_days
        stale = [r[0] for r in self.db.execute(
            "SELECT asset_id FROM assets WHERE certification='certified' "
            "AND certified_on != '' AND julianday(?) - julianday(certified_on) > ?",
            (as_of, max_age_days))]
        for asset_id in stale:
            self.db.execute("UPDATE assets SET certification='expired' WHERE asset_id=?",
                            (asset_id,))
            self._log(asset_id, "certification_expired", f"older than {max_age_days}d", as_of)
        self.db.commit()
        return sorted(stale)

    def dashboard(self, as_of: str, stale_days: int = 90) -> dict:
        q = lambda sql, *p: self.db.execute(sql, p).fetchone()[0]
        total = q("SELECT COUNT(*) FROM assets")
        by_platform = dict(self.db.execute(
            "SELECT platform,COUNT(*) FROM assets GROUP BY platform ORDER BY platform"))
        by_lifecycle = dict(self.db.execute(
            "SELECT lifecycle,COUNT(*) FROM assets GROUP BY lifecycle ORDER BY lifecycle"))
        unowned = [r[0] for r in self.db.execute(
            "SELECT asset_id FROM assets WHERE owner='' AND lifecycle='active' ORDER BY asset_id")]
        uncertified_active = [r[0] for r in self.db.execute(
            "SELECT asset_id FROM assets WHERE lifecycle='active' "
            "AND certification!='certified' ORDER BY asset_id")]
        stale = [r[0] for r in self.db.execute(
            "SELECT asset_id FROM assets WHERE lifecycle='active' AND last_used!='' "
            "AND julianday(?) - julianday(last_used) > ? ORDER BY asset_id",
            (as_of, stale_days))]
        certified = q("SELECT COUNT(*) FROM assets WHERE lifecycle='active' "
                      "AND certification='certified'")
        active = q("SELECT COUNT(*) FROM assets WHERE lifecycle='active'")
        return {
            "as_of": as_of, "total_assets": total, "active_assets": active,
            "by_platform": by_platform, "by_lifecycle": by_lifecycle,
            "certified_active": certified,
            "certified_share_active": round(certified / active, 4) if active else 0.0,
            "unowned_active": unowned,
            "uncertified_active": uncertified_active,
            "stale_active": stale,
            "history_events": q("SELECT COUNT(*) FROM history"),
        }


def run_reporting_governance(as_of: str = "2026-12-10") -> dict:
    repo = GovernanceRepository()
    repo.load(seed_assets(), on=as_of)
    expired = repo.expire_stale_certifications(as_of)
    # Stewardship fix-up pass: assign the two unowned active assets, certify one.
    repo.assign_owner("A003", "di-stars", "a.steward", as_of)
    repo.assign_owner("A009", "di-governance", "g.steward", as_of)
    repo.certify("A009", as_of)
    report = repo.dashboard(as_of)
    report["expired_this_run"] = expired
    return report
