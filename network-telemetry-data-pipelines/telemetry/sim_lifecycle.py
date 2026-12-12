"""SIM/eSIM lifecycle + cloud-migration validation + agentic ops triage.

Added Dec 12, 2026 for the AT&T Sr Specialist Wireless Cloud Engineer
role (R-130984, Bothell WA): modernization and cloud migration of
wireless platforms managing SIM/eSIM lifecycles, testing/validation/
troubleshooting of migration steps, and automation / agentic AI for
platform efficiency and reliability.

Demo logic only. All profiles, devices and cloud targets are synthetic
and seeded; no real carrier, SIM, eSIM, subscriber, AWS/Azure/GCP
account or production platform is touched, and no model is called.
The "agent" is a deterministic rule engine over health signals, so
every triage run is reproducible offline; a real LLM tool-calling
client would plug into the same propose/approve interface.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# ICCID: 19-20 digits, starts with 89 (telecom issuer prefix).
_ICCID_RE = re.compile(r"^89\d{17,18}$")
# IMSI: 15 digits.
_IMSI_RE = re.compile(r"^\d{15}$")

CLOUDS = ("aws", "azure", "gcp")

# Legal SIM/eSIM profile lifecycle transitions.
TRANSITIONS = {
    "manufactured": {"provisioned", "retired"},
    "provisioned": {"active", "suspended", "retired"},
    "active": {"suspended", "retired"},
    "suspended": {"active", "retired"},
    "retired": set(),
}


@dataclass
class SimProfile:
    iccid: str
    imsi: str
    kind: str  # "sim" or "esim"
    state: str = "manufactured"
    cloud: str | None = None  # platform hosting the profile record
    history: list[str] = field(default_factory=list)

    def transition(self, target: str) -> str:
        if target not in TRANSITIONS.get(self.state, set()):
            raise ValueError(
                f"illegal SIM lifecycle transition {self.state} -> {target} "
                f"for {self.iccid}"
            )
        self.history.append(f"{self.state}->{target}")
        self.state = target
        return self.state


class SimRegistry:
    """Registry of SIM/eSIM profiles with validated identifiers."""

    def __init__(self) -> None:
        self._profiles: dict[str, SimProfile] = {}

    def register(self, iccid: str, imsi: str, kind: str) -> SimProfile:
        if not _ICCID_RE.match(iccid):
            raise ValueError(f"invalid ICCID: {iccid!r} (19-20 digits, 89 prefix)")
        if not _IMSI_RE.match(imsi):
            raise ValueError(f"invalid IMSI: {imsi!r} (15 digits)")
        if kind not in ("sim", "esim"):
            raise ValueError(f"kind must be 'sim' or 'esim', got {kind!r}")
        if iccid in self._profiles:
            raise ValueError(f"duplicate ICCID: {iccid}")
        if any(p.imsi == imsi for p in self._profiles.values()):
            raise ValueError(f"duplicate IMSI: {imsi}")
        profile = SimProfile(iccid=iccid, imsi=imsi, kind=kind)
        self._profiles[iccid] = profile
        return profile

    def get(self, iccid: str) -> SimProfile:
        if iccid not in self._profiles:
            raise KeyError(f"unknown ICCID: {iccid}")
        return self._profiles[iccid]

    def summary(self) -> dict:
        by_state: dict[str, int] = {}
        by_kind: dict[str, int] = {}
        by_cloud: dict[str, int] = {}
        for p in self._profiles.values():
            by_state[p.state] = by_state.get(p.state, 0) + 1
            by_kind[p.kind] = by_kind.get(p.kind, 0) + 1
            by_cloud[p.cloud or "on-prem"] = by_cloud.get(p.cloud or "on-prem", 0) + 1
        return {
            "total": len(self._profiles),
            "by_state": by_state,
            "by_kind": by_kind,
            "by_cloud": by_cloud,
        }


def validate_migration_plan(plan: dict) -> list[str]:
    """Validate a SIM-platform cloud-migration plan; return plain errors.

    A plan names a target cloud, a wave size, and the checks that must
    pass before cutover (testing, validation, rollback readiness).
    """
    errors: list[str] = []
    if plan.get("target_cloud") not in CLOUDS:
        errors.append(f"target_cloud must be one of {CLOUDS}")
    wave = plan.get("wave_size")
    if not isinstance(wave, int) or wave <= 0:
        errors.append("wave_size must be a positive integer")
    checks = plan.get("pre_cutover_checks") or []
    for required in ("data_reconciliation", "lifecycle_smoke_test", "rollback_plan"):
        if required not in checks:
            errors.append(f"missing pre-cutover check: {required}")
    if plan.get("downtime_minutes", 0) < 0:
        errors.append("downtime_minutes cannot be negative")
    return errors


def migrate_wave(registry: SimRegistry, iccids: list[str], plan: dict) -> dict:
    """Migrate one wave of profiles to the target cloud, with validation.

    Retired profiles and unknown ICCIDs are reported, never silently
    skipped; a wave larger than the plan's wave_size is rejected whole.
    """
    errors = validate_migration_plan(plan)
    if errors:
        raise ValueError("invalid migration plan: " + "; ".join(errors))
    if len(iccids) > plan["wave_size"]:
        raise ValueError(
            f"wave of {len(iccids)} exceeds planned wave_size {plan['wave_size']}"
        )
    migrated, rejected = [], []
    for iccid in iccids:
        try:
            profile = registry.get(iccid)
        except KeyError:
            rejected.append({"iccid": iccid, "reason": "unknown ICCID"})
            continue
        if profile.state == "retired":
            rejected.append({"iccid": iccid, "reason": "retired profile"})
            continue
        if profile.cloud == plan["target_cloud"]:
            rejected.append({"iccid": iccid, "reason": "already on target cloud"})
            continue
        profile.cloud = plan["target_cloud"]
        profile.history.append(f"migrated->{plan['target_cloud']}")
        migrated.append(iccid)
    return {
        "target_cloud": plan["target_cloud"],
        "migrated": migrated,
        "rejected": rejected,
        "success_rate": (len(migrated) / len(iccids)) if iccids else 1.0,
    }


def agentic_triage(signals: dict) -> list[dict]:
    """Deterministic agentic-ops triage over platform health signals.

    Returns proposed actions (never auto-executed) with the evidence
    that triggered each one, ordered by severity. A human approves
    before anything runs — the same propose/approve split an LLM
    agent with tools would use.
    """
    actions: list[dict] = []
    error_rate = signals.get("provisioning_error_rate", 0.0)
    if error_rate > 0.05:
        actions.append({
            "action": "pause_provisioning_wave",
            "severity": "high",
            "evidence": f"provisioning_error_rate={error_rate:.3f} > 0.05",
        })
    stuck = signals.get("profiles_stuck_suspended", 0)
    if stuck > 100:
        actions.append({
            "action": "audit_suspended_profiles",
            "severity": "medium",
            "evidence": f"profiles_stuck_suspended={stuck} > 100",
        })
    latency = signals.get("activation_latency_p95_s", 0.0)
    if latency > 60:
        actions.append({
            "action": "scale_activation_workers",
            "severity": "medium",
            "evidence": f"activation_latency_p95_s={latency} > 60",
        })
    if signals.get("migration_reconciliation_mismatches", 0) > 0:
        actions.append({
            "action": "halt_migration_and_reconcile",
            "severity": "high",
            "evidence": (
                "migration_reconciliation_mismatches="
                f"{signals['migration_reconciliation_mismatches']} > 0"
            ),
        })
    order = {"high": 0, "medium": 1, "low": 2}
    return sorted(actions, key=lambda a: order[a["severity"]])
