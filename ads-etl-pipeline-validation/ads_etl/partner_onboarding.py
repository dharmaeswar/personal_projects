"""Partner audience onboarding with privacy-compliant consent handling.

Ads products onboard audience segments from third-party partners through
secure data exchange, and the onboarding must respect the user's privacy
choices: explicit consent under GDPR, honoured opt-outs under CCPA, and
no raw identifiers ever leaving the platform. This module models that
flow in standard-library-only Python over seeded, synthetic data:

- partners register with a region and the purposes they may use data for;
- users record explicit consent per purpose, or opt out entirely;
- onboarding hashes every raw identifier (SHA-256) before it is stored
  or shared, so no email or device id ever appears in an accepted record
  or an exchange payload;
- a record is accepted only when the partner is registered, the purpose
  is allowed for that partner, the user consented to that purpose, and
  the user has not opted out — every rejection names its reason;
- segment exports apply the same minimum-cell-size gate as
  ``privacy.py``: a segment with fewer than ``min_cell_size`` members
  is suppressed, not published;
- every decision lands in an audit log, so any onboarding or export can
  be traced back to the consent record behind it.

Honest limits: this is an in-memory model, not a production onboarding
service. There is no real partner API, no encryption at rest, and no
legal advice — GDPR and CCPA are modelled as consent/opt-out rules only.
"""

from __future__ import annotations

import hashlib

DEFAULT_MIN_CELL_SIZE = 5
_HASH_SALT = "ads-etl-partner-onboarding-v1"

REGIONS = ("EU", "US", "OTHER")
PURPOSES = ("targeting", "measurement", "personalization")


def pseudonymise(identifier: str) -> str:
    """Return the stable pseudonymous id for a raw identifier.

    The raw value (an email or device id in a real system) is normalised
    to lower case, salted, and hashed with SHA-256. Only the hex digest
    is ever stored or shared.
    """
    normalised = identifier.strip().lower()
    return hashlib.sha256(f"{_HASH_SALT}:{normalised}".encode("utf-8")).hexdigest()


class OnboardingStore:
    """In-memory registry of partners, consent records and audit entries."""

    def __init__(self) -> None:
        self.partners: dict[str, dict] = {}
        self.consent: dict[str, dict] = {}
        self.onboarded: dict[str, list[dict]] = {}
        self.audit: list[dict] = []
        self._seq = 0

    def _log(self, action: str, partner_id: str | None, user_hash: str | None, detail: str) -> None:
        self._seq += 1
        self.audit.append(
            {
                "seq": self._seq,
                "action": action,
                "partner_id": partner_id,
                "user_hash": user_hash,
                "detail": detail,
            }
        )


def register_partner(store: OnboardingStore, partner_id: str, name: str, region: str, purposes) -> dict:
    """Register a third-party partner for secure data exchange.

    ``region`` must be one of EU / US / OTHER and ``purposes`` a non-empty
    subset of targeting, measurement, personalization. Raises ValueError
    on bad input or a duplicate partner id.
    """
    if not partner_id or not name:
        raise ValueError("partner_id and name are required")
    if region not in REGIONS:
        raise ValueError(f"region must be one of {REGIONS}")
    purpose_set = set(purposes or [])
    if not purpose_set:
        raise ValueError("at least one purpose is required")
    unknown = purpose_set - set(PURPOSES)
    if unknown:
        raise ValueError(f"unknown purposes: {sorted(unknown)}")
    if partner_id in store.partners:
        raise ValueError(f"partner already registered: {partner_id}")
    partner = {"partner_id": partner_id, "name": name, "region": region, "purposes": sorted(purpose_set)}
    store.partners[partner_id] = partner
    store._log("partner_registered", partner_id, None, f"{name} ({region}) for {', '.join(sorted(purpose_set))}")
    return partner


def record_consent(store: OnboardingStore, user_id: str, purposes, region: str) -> dict:
    """Record a user's explicit consent for one or more purposes.

    Consent is per purpose: a user may consent to measurement but not to
    targeting. Recording consent clears a previous opt-out for that user.
    Raises ValueError on an unknown purpose or region.
    """
    if region not in REGIONS:
        raise ValueError(f"region must be one of {REGIONS}")
    purpose_set = set(purposes or [])
    unknown = purpose_set - set(PURPOSES)
    if unknown:
        raise ValueError(f"unknown purposes: {sorted(unknown)}")
    user_hash = pseudonymise(user_id)
    record = {
        "user_hash": user_hash,
        "purposes": sorted(purpose_set),
        "region": region,
        "opted_out": False,
    }
    store.consent[user_hash] = record
    store._log("consent_recorded", None, user_hash, f"{region}: {', '.join(sorted(purpose_set)) or 'none'}")
    return record


def opt_out(store: OnboardingStore, user_id: str) -> dict:
    """Record a user's opt-out (CCPA-style) and drop them from segments.

    The user is removed from every onboarded segment in this store and
    marked opted out, so later onboarding attempts reject them. The audit
    log keeps the hashed id, never the raw identifier.
    """
    user_hash = pseudonymise(user_id)
    record = store.consent.get(user_hash)
    if record is None:
        record = {"user_hash": user_hash, "purposes": [], "region": "OTHER", "opted_out": True}
        store.consent[user_hash] = record
    else:
        record["opted_out"] = True
    removed = 0
    for members in store.onboarded.values():
        before = len(members)
        members[:] = [m for m in members if m["user_hash"] != user_hash]
        removed += before - len(members)
    store._log("opt_out", None, user_hash, f"opted out; removed from {removed} onboarded segment(s)")
    return record


def onboard_audience(
    store: OnboardingStore,
    partner_id: str,
    purpose: str,
    records: list[dict],
) -> dict:
    """Onboard a partner audience segment with consent enforcement.

    Each record is ``{"user_id": <raw id>, "segment": <name>}``. A record
    is accepted only when: the partner exists, the purpose is allowed
    for that partner, the user consented to that purpose, and the user
    has not opted out. GDPR-region users need explicit recorded consent
    (a missing consent record is a rejection, not an implicit yes).
    Accepted entries carry only the hashed id and the segment name.
    Rejected entries carry the hashed id and a plain reason. Returns
    ``{"accepted": [...], "rejected": [...]}``.
    """
    if partner_id not in store.partners:
        raise ValueError(f"unknown partner: {partner_id}")
    partner = store.partners[partner_id]
    if purpose not in partner["purposes"]:
        raise ValueError(f"purpose '{purpose}' not allowed for partner {partner_id}")
    if purpose not in PURPOSES:
        raise ValueError(f"unknown purpose: {purpose}")

    accepted: list[dict] = []
    rejected: list[dict] = []
    for record in records:
        user_hash = pseudonymise(record["user_id"])
        consent = store.consent.get(user_hash)
        if consent is None:
            reason = "no consent record on file"
        elif consent["opted_out"]:
            reason = "user opted out"
        elif purpose not in consent["purposes"]:
            reason = f"no consent for purpose '{purpose}'"
        else:
            reason = ""
        if reason:
            rejected.append({"user_hash": user_hash, "segment": record["segment"], "reason": reason})
            store._log("onboard_rejected", partner_id, user_hash, reason)
            continue
        entry = {"user_hash": user_hash, "segment": record["segment"], "purpose": purpose}
        key = f"{partner_id}:{record['segment']}"
        members = store.onboarded.setdefault(key, [])
        if all(m["user_hash"] != user_hash for m in members):
            members.append(entry)
        accepted.append(entry)
        store._log("onboard_accepted", partner_id, user_hash, f"{purpose} / {record['segment']}")
    return {"accepted": accepted, "rejected": rejected}


def export_segment(
    store: OnboardingStore,
    partner_id: str,
    purpose: str,
    segment: str,
    min_cell_size: int = DEFAULT_MIN_CELL_SIZE,
) -> dict:
    """Build a secure-exchange payload for one onboarded segment.

    Returns ``{"status": "published", "payload": {...}}`` with hashed ids
    only, or ``{"status": "suppressed", ...}`` when the segment has fewer
    than ``min_cell_size`` members — a small segment is never published,
    matching the minimum-cell-size gate in ``privacy.py``. Raises
    ValueError for an unknown partner or a purpose the partner may not use.
    """
    if partner_id not in store.partners:
        raise ValueError(f"unknown partner: {partner_id}")
    partner = store.partners[partner_id]
    if purpose not in partner["purposes"]:
        raise ValueError(f"purpose '{purpose}' not allowed for partner {partner_id}")
    if min_cell_size < 1:
        raise ValueError("min_cell_size must be at least 1")
    key = f"{partner_id}:{segment}"
    members = [m for m in store.onboarded.get(key, []) if m["purpose"] == purpose]
    if len(members) < min_cell_size:
        store._log(
            "export_suppressed",
            partner_id,
            None,
            f"{segment} ({purpose}): {len(members)} members, below min cell size {min_cell_size}",
        )
        return {
            "status": "suppressed",
            "partner_id": partner_id,
            "segment": segment,
            "purpose": purpose,
            "member_count": len(members),
            "suppression_reason": f"fewer than {min_cell_size} members",
        }
    payload = {
        "partner_id": partner_id,
        "segment": segment,
        "purpose": purpose,
        "region": partner["region"],
        "member_ids": sorted(m["user_hash"] for m in members),
    }
    store._log("export_published", partner_id, None, f"{segment} ({purpose}): {len(members)} members")
    return {"status": "published", "partner_id": partner_id, "segment": segment, "purpose": purpose, "payload": payload}
