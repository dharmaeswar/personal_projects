"""Sovereign AI platform administration (synthetic, offline).

Added Dec 15, 2026 for the Palantir Full Stack Software Engineer -
Sovereign AI Platform role: infrastructure and user-facing tools to
integrate, secure and monitor AI models and agents across data and UX
modalities (images, audio, maps, live video, satellite imagery).

This module is the platform-admin core behind such a UI:
- a registry of models/agents with version, modality and residency;
- an access policy (role + clearance + data-residency) checked before
  any model can be invoked or any asset viewed;
- multimodal asset records with retention and classification;
- invocation monitoring (latency, errors, cost) with alert rules;
- a dashboard payload (plain dicts/JSON) a frontend can render, plus
  an audit trail of every admin decision.

All data is synthetic and seeded. No network, no real models.
"""

from __future__ import annotations

from dataclasses import dataclass, field

MODALITIES = ("text", "image", "audio", "map", "video", "satellite")
CLEARANCES = ("public", "internal", "restricted")
ROLES = ("viewer", "developer", "admin")


@dataclass
class ModelEntry:
    model_id: str
    name: str
    version: str
    modalities: tuple
    residency: str            # region the model/data must stay in
    classification: str       # minimum clearance to invoke
    status: str = "active"    # active | deprecated | disabled

    def __post_init__(self):
        bad = [m for m in self.modalities if m not in MODALITIES]
        if bad:
            raise ValueError(f"unknown modalities: {bad}")
        if self.classification not in CLEARANCES:
            raise ValueError(f"unknown classification: {self.classification}")


@dataclass
class Asset:
    asset_id: str
    modality: str
    residency: str
    classification: str
    retention_days: int

    def __post_init__(self):
        if self.modality not in MODALITIES:
            raise ValueError(f"unknown modality: {self.modality}")
        if self.classification not in CLEARANCES:
            raise ValueError(f"unknown classification: {self.classification}")
        if self.retention_days <= 0:
            raise ValueError("retention_days must be positive")


@dataclass
class Principal:
    user_id: str
    role: str
    clearance: str
    residency: str

    def __post_init__(self):
        if self.role not in ROLES:
            raise ValueError(f"unknown role: {self.role}")
        if self.clearance not in CLEARANCES:
            raise ValueError(f"unknown clearance: {self.clearance}")


def _cleared(principal: Principal, classification: str) -> bool:
    return CLEARANCES.index(principal.clearance) >= CLEARANCES.index(classification)


@dataclass
class Invocation:
    model_id: str
    user_id: str
    modality: str
    latency_ms: float
    ok: bool
    cost_usd: float


@dataclass
class SovereignPlatform:
    models: dict = field(default_factory=dict)
    assets: dict = field(default_factory=dict)
    invocations: list = field(default_factory=list)
    audit: list = field(default_factory=list)

    # -- registry -----------------------------------------------------
    def register_model(self, entry: ModelEntry) -> ModelEntry:
        if entry.model_id in self.models:
            raise ValueError(f"model already registered: {entry.model_id}")
        self.models[entry.model_id] = entry
        self.audit.append({"action": "register_model", "model_id": entry.model_id})
        return entry

    def set_status(self, principal: Principal, model_id: str, status: str):
        if principal.role != "admin":
            raise PermissionError("only admin can change model status")
        if status not in ("active", "deprecated", "disabled"):
            raise ValueError(f"unknown status: {status}")
        self.models[model_id].status = status
        self.audit.append({"action": "set_status", "model_id": model_id,
                           "status": status, "by": principal.user_id})

    def add_asset(self, asset: Asset) -> Asset:
        if asset.asset_id in self.assets:
            raise ValueError(f"asset already registered: {asset.asset_id}")
        self.assets[asset.asset_id] = asset
        return asset

    # -- access policy --------------------------------------------------
    def can_invoke(self, principal: Principal, model_id: str, modality: str):
        """Return (allowed, reason). Deny-by-default, residency-bound."""
        model = self.models.get(model_id)
        if model is None:
            return False, "unknown model"
        if model.status != "active":
            return False, f"model is {model.status}"
        if modality not in model.modalities:
            return False, f"model does not support {modality}"
        if principal.residency != model.residency:
            return False, "data residency mismatch"
        if not _cleared(principal, model.classification):
            return False, "insufficient clearance"
        return True, "allowed"

    def visible_assets(self, principal: Principal):
        return [a for a in self.assets.values()
                if a.residency == principal.residency
                and _cleared(principal, a.classification)]

    # -- invocation + monitoring ---------------------------------------
    def invoke(self, principal: Principal, model_id: str, modality: str,
               latency_ms: float, ok: bool = True, cost_usd: float = 0.0):
        allowed, reason = self.can_invoke(principal, model_id, modality)
        self.audit.append({"action": "invoke", "model_id": model_id,
                           "by": principal.user_id, "allowed": allowed,
                           "reason": reason})
        if not allowed:
            raise PermissionError(reason)
        inv = Invocation(model_id, principal.user_id, modality,
                         latency_ms, ok, cost_usd)
        self.invocations.append(inv)
        return inv

    def model_health(self, model_id: str) -> dict:
        rows = [i for i in self.invocations if i.model_id == model_id]
        if not rows:
            return {"model_id": model_id, "calls": 0, "error_rate": 0.0,
                    "p95_latency_ms": 0.0, "cost_usd": 0.0, "alerts": []}
        lat = sorted(i.latency_ms for i in rows)
        p95 = lat[min(len(lat) - 1, int(0.95 * len(lat)))]
        error_rate = sum(1 for i in rows if not i.ok) / len(rows)
        alerts = []
        if error_rate > 0.05:
            alerts.append("error_rate_above_5pct")
        if p95 > 2000:
            alerts.append("p95_latency_above_2000ms")
        return {"model_id": model_id, "calls": len(rows),
                "error_rate": round(error_rate, 4),
                "p95_latency_ms": p95,
                "cost_usd": round(sum(i.cost_usd for i in rows), 4),
                "alerts": alerts}

    # -- frontend payload ------------------------------------------------
    def dashboard_payload(self, principal: Principal) -> dict:
        """Everything an admin UI needs in one JSON-able dict."""
        return {
            "principal": {"user_id": principal.user_id, "role": principal.role,
                          "clearance": principal.clearance,
                          "residency": principal.residency},
            "models": [
                {"model_id": m.model_id, "name": m.name, "version": m.version,
                 "modalities": list(m.modalities), "residency": m.residency,
                 "classification": m.classification, "status": m.status,
                 "health": self.model_health(m.model_id)}
                for m in self.models.values()
            ],
            "visible_assets": [
                {"asset_id": a.asset_id, "modality": a.modality,
                 "classification": a.classification,
                 "retention_days": a.retention_days}
                for a in self.visible_assets(principal)
            ],
            "audit_events": len(self.audit),
        }


def seeded_platform() -> SovereignPlatform:
    """Deterministic synthetic demo data (no real models or assets)."""
    p = SovereignPlatform()
    p.register_model(ModelEntry("vision-1", "Vision Inspector", "1.2",
                                ("image", "video", "satellite"),
                                "us-east", "internal"))
    p.register_model(ModelEntry("agent-1", "Ops Agent", "0.9",
                                ("text", "map"), "us-east", "restricted"))
    p.register_model(ModelEntry("audio-1", "Audio Transcriber", "2.0",
                                ("audio",), "eu-west", "internal"))
    p.add_asset(Asset("img-001", "image", "us-east", "internal", 90))
    p.add_asset(Asset("sat-001", "satellite", "us-east", "restricted", 365))
    p.add_asset(Asset("aud-001", "audio", "eu-west", "internal", 30))
    dev = Principal("dev-1", "developer", "restricted", "us-east")
    for i in range(20):
        p.invoke(dev, "vision-1", "image", latency_ms=300 + 10 * i,
                 ok=i != 0, cost_usd=0.01)
    return p
