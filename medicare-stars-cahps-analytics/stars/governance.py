"""DI STARS reporting-governance layer (added Dec 10, 2026).

Governance reporting over Data Intelligence (DI) assets that feed Stars
reporting: an asset inventory with ownership, certification workflow state,
lifecycle stage, and compliance checks, plus a summary report that flags
assets blocking a trustworthy Stars publish.

All assets are synthetic and seeded here. No real CVS/Aetna, Medicare or
CMS data, and no claim of production governance tooling.
"""
from __future__ import annotations

from dataclasses import dataclass, field

CERT_STATES = ("draft", "in_review", "certified", "expired")
LIFECYCLES = ("active", "deprecated", "retired")


@dataclass
class DIAsset:
    asset_id: str
    name: str
    kind: str  # report | dashboard | dataset | measure_feed
    owner: str  # accountable team; "" means unowned
    certification: str = "draft"
    lifecycle: str = "active"
    last_refreshed_days_ago: int = 0
    refresh_sla_days: int = 7
    consumers: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.certification not in CERT_STATES:
            raise ValueError(f"bad certification state: {self.certification}")
        if self.lifecycle not in LIFECYCLES:
            raise ValueError(f"bad lifecycle: {self.lifecycle}")


def seed_inventory() -> list[DIAsset]:
    """Synthetic DI asset inventory for Stars reporting governance."""
    return [
        DIAsset("DI-001", "Stars measure rates dashboard", "dashboard",
                "stars-analytics", "certified", "active", 1, 7, ["leadership"]),
        DIAsset("DI-002", "CAHPS top-box report", "report",
                "member-experience", "certified", "active", 2, 7, ["quality"]),
        DIAsset("DI-003", "HEDIS numerator feed", "measure_feed",
                "quality-data", "in_review", "active", 3, 7, ["stars-analytics"]),
        DIAsset("DI-004", "Legacy stars workbook", "report",
                "", "expired", "deprecated", 45, 7, []),
        DIAsset("DI-005", "Member adherence dataset", "dataset",
                "pharmacy-analytics", "certified", "active", 12, 7,
                ["stars-analytics"]),
        DIAsset("DI-006", "Retired cut-point table", "dataset",
                "stars-analytics", "expired", "retired", 200, 30, []),
        DIAsset("DI-007", "Governance compliance extract", "dataset",
                "di-governance", "certified", "active", 0, 1, ["audit"]),
        DIAsset("DI-008", "Ad hoc plan comparison", "dashboard",
                "", "draft", "active", 5, 7, ["leadership"]),
    ]


def compliance_findings(asset: DIAsset) -> list[str]:
    """Governance compliance rules; each finding names the rule that fired."""
    findings = []
    if asset.lifecycle == "retired":
        return findings  # retired assets are out of compliance scope
    if not asset.owner:
        findings.append("unowned_asset")
    if asset.certification == "expired":
        findings.append("certification_expired")
    if asset.certification == "draft" and asset.consumers:
        findings.append("uncertified_in_use")
    if asset.last_refreshed_days_ago > asset.refresh_sla_days:
        findings.append("refresh_sla_breach")
    if asset.lifecycle == "deprecated" and asset.consumers:
        findings.append("deprecated_with_consumers")
    return findings


def publish_ready(asset: DIAsset) -> bool:
    """An asset may feed a published Stars report only when certified,
    owned, active, and inside its refresh SLA."""
    return (
        asset.certification == "certified"
        and bool(asset.owner)
        and asset.lifecycle == "active"
        and asset.last_refreshed_days_ago <= asset.refresh_sla_days
    )


def certify(asset: DIAsset, reviewer: str) -> DIAsset:
    """Certification workflow step: draft/in_review -> certified.
    Certification requires an owner and a named reviewer."""
    if asset.certification == "certified":
        raise ValueError(f"{asset.asset_id} already certified")
    if not asset.owner:
        raise ValueError(f"{asset.asset_id} has no owner; cannot certify")
    if not reviewer:
        raise ValueError("certification requires a reviewer")
    asset.certification = "certified"
    return asset


def governance_summary(assets: list[DIAsset]) -> dict:
    """Summary report for governance review: inventory counts, ownership,
    certification coverage, compliance findings, publish blockers."""
    in_scope = [a for a in assets if a.lifecycle != "retired"]
    findings = {a.asset_id: compliance_findings(a) for a in in_scope}
    findings = {k: v for k, v in findings.items() if v}
    certified = [a for a in in_scope if a.certification == "certified"]
    return {
        "total_assets": len(assets),
        "in_scope_assets": len(in_scope),
        "retired_assets": len(assets) - len(in_scope),
        "unowned_assets": sorted(a.asset_id for a in in_scope if not a.owner),
        "certified_assets": len(certified),
        "certification_coverage": (
            round(len(certified) / len(in_scope), 4) if in_scope else 0.0
        ),
        "findings": findings,
        "publish_blockers": sorted(
            a.asset_id for a in in_scope if a.consumers and not publish_ready(a)
        ),
        "owners": sorted({a.owner for a in in_scope if a.owner}),
    }
