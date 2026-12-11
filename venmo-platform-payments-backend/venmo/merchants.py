"""Merchant onboarding, business profiles and commerce discovery.

Added Dec 11, 2026 for the PayPal — Software Engineer role
(R0139261, New York City / Austin; Venmo Commerce and Pay with Venmo):
the JD's backend scope is checkout, merchant onboarding, business
profiles and commerce discovery. This module models the merchant side
of that scope on synthetic data only:

- Onboarding is a state machine: APPLIED -> UNDER_REVIEW -> APPROVED
  or REJECTED (with a plain-language reason). A merchant can accept
  checkout payments only once APPROVED.
- Applying is idempotent: a retry with the same idempotency key
  returns the original application instead of creating a duplicate,
  and the same business email cannot hold two live applications.
- Business profiles (display name, category, description, website,
  logo reference) can be updated after approval; the legal name and
  tax identifier captured at onboarding never change through the
  profile route.
- Commerce discovery searches APPROVED merchants only, by keyword
  over name/description and by category, ranked by exact-name match
  first, then name. Rejected or pending merchants never appear.
- Checkout eligibility is a single explicit check the checkout flow
  calls before money moves, returning every blocking reason.

No real business data, tax identifiers or payout accounts are used;
payout destinations are opaque synthetic tokens.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field

CATEGORIES = {
    "retail", "food_and_drink", "travel", "entertainment",
    "health", "services", "digital_goods", "charity", "other",
}

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_TAX_LAST4 = re.compile(r"^\d{4}$")

APPLIED = "applied"
UNDER_REVIEW = "under_review"
APPROVED = "approved"
REJECTED = "rejected"
_LIVE = {APPLIED, UNDER_REVIEW, APPROVED}


@dataclass
class Merchant:
    merchant_id: str
    legal_name: str
    business_email: str
    category: str
    tax_id_last4: str
    payout_token: str
    status: str = APPLIED
    display_name: str = ""
    description: str = ""
    website: str = ""
    logo_ref: str = ""
    rejection_reason: str = ""
    history: list = field(default_factory=list)

    def public_profile(self) -> dict:
        """What discovery and checkout clients may see. Never includes
        the tax identifier or payout token."""
        return {
            "merchant_id": self.merchant_id,
            "display_name": self.display_name or self.legal_name,
            "category": self.category,
            "description": self.description,
            "website": self.website,
            "logo_ref": self.logo_ref,
            "status": self.status,
            "accepts_checkout": self.status == APPROVED,
        }


class MerchantService:
    def __init__(self) -> None:
        self.merchants: dict[str, Merchant] = {}
        self._by_idempotency_key: dict[str, str] = {}

    # -- onboarding -------------------------------------------------
    def apply(self, legal_name: str, business_email: str, category: str,
              tax_id_last4: str, payout_token: str,
              display_name: str = "", description: str = "",
              website: str = "",
              idempotency_key: str | None = None) -> Merchant:
        if idempotency_key and idempotency_key in self._by_idempotency_key:
            return self.merchants[self._by_idempotency_key[idempotency_key]]
        if not legal_name or not legal_name.strip():
            raise ValueError("legal_name is required")
        if not _EMAIL.match(business_email or ""):
            raise ValueError("business_email must be a valid email address")
        if category not in CATEGORIES:
            raise ValueError(
                f"category must be one of {sorted(CATEGORIES)}")
        if not _TAX_LAST4.match(tax_id_last4 or ""):
            raise ValueError("tax_id_last4 must be exactly 4 digits")
        if not payout_token or not payout_token.startswith("payout_"):
            raise ValueError("payout_token must be an opaque payout_ token")
        for existing in self.merchants.values():
            if (existing.business_email == business_email
                    and existing.status in _LIVE):
                raise ValueError(
                    "a live merchant application already exists for "
                    "this business_email")
        merchant = Merchant(
            merchant_id=f"merch_{uuid.uuid4().hex[:12]}",
            legal_name=legal_name.strip(),
            business_email=business_email,
            category=category,
            tax_id_last4=tax_id_last4,
            payout_token=payout_token,
            display_name=display_name.strip(),
            description=description.strip(),
            website=website.strip(),
        )
        merchant.history.append((APPLIED, "application received"))
        self.merchants[merchant.merchant_id] = merchant
        if idempotency_key:
            self._by_idempotency_key[idempotency_key] = merchant.merchant_id
        return merchant

    def start_review(self, merchant_id: str) -> Merchant:
        merchant = self._get(merchant_id)
        if merchant.status != APPLIED:
            raise ValueError(
                f"cannot start review from status {merchant.status}")
        merchant.status = UNDER_REVIEW
        merchant.history.append((UNDER_REVIEW, "identity and risk review"))
        return merchant

    def decide(self, merchant_id: str, approve: bool,
               reason: str = "") -> Merchant:
        merchant = self._get(merchant_id)
        if merchant.status != UNDER_REVIEW:
            raise ValueError(
                f"cannot decide from status {merchant.status}; "
                "start review first")
        if approve:
            merchant.status = APPROVED
            merchant.history.append((APPROVED, "approved for checkout"))
        else:
            if not reason.strip():
                raise ValueError("a rejection reason is required")
            merchant.status = REJECTED
            merchant.rejection_reason = reason.strip()
            merchant.history.append((REJECTED, merchant.rejection_reason))
        return merchant

    # -- business profile -------------------------------------------
    def update_profile(self, merchant_id: str, display_name=None,
                       description=None, website=None,
                       logo_ref=None) -> Merchant:
        merchant = self._get(merchant_id)
        if merchant.status == REJECTED:
            raise ValueError("a rejected merchant has no public profile")
        if display_name is not None:
            if not display_name.strip():
                raise ValueError("display_name cannot be blank")
            merchant.display_name = display_name.strip()
        if description is not None:
            merchant.description = description.strip()[:280]
        if website is not None:
            if website and not website.startswith(("https://", "http://")):
                raise ValueError("website must start with http:// or https://")
            merchant.website = website.strip()
        if logo_ref is not None:
            merchant.logo_ref = logo_ref.strip()
        return merchant

    # -- commerce discovery -----------------------------------------
    def discover(self, query: str = "", category: str | None = None,
                 limit: int = 20) -> list[dict]:
        if category is not None and category not in CATEGORIES:
            raise ValueError(
                f"category must be one of {sorted(CATEGORIES)}")
        needle = (query or "").strip().lower()
        hits = []
        for merchant in self.merchants.values():
            if merchant.status != APPROVED:
                continue
            if category and merchant.category != category:
                continue
            name = (merchant.display_name or merchant.legal_name).lower()
            haystack = f"{name} {merchant.description.lower()}"
            if needle and needle not in haystack:
                continue
            exact = 0 if needle and name == needle else 1
            starts = 0 if needle and name.startswith(needle) else 1
            hits.append(((exact, starts, name), merchant))
        hits.sort(key=lambda item: item[0])
        return [m.public_profile() for _, m in hits[:max(1, limit)]]

    # -- checkout gate ----------------------------------------------
    def checkout_eligibility(self, merchant_id: str) -> dict:
        merchant = self._get(merchant_id)
        reasons = []
        if merchant.status == APPLIED:
            reasons.append("merchant application has not been reviewed yet")
        elif merchant.status == UNDER_REVIEW:
            reasons.append("merchant is still under review")
        elif merchant.status == REJECTED:
            reasons.append(
                f"merchant was rejected: {merchant.rejection_reason}")
        return {"merchant_id": merchant_id,
                "eligible": not reasons, "reasons": reasons}

    def _get(self, merchant_id: str) -> Merchant:
        try:
            return self.merchants[merchant_id]
        except KeyError:
            raise ValueError(f"unknown merchant {merchant_id}") from None
