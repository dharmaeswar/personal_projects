"""Mid-market industry-vertical onboarding (Intuit SWE 2 update, Dec 2026).

Models the Enterprise Builders problem in miniature: one core product that
expands into many industries through vertical templates instead of forks.
Each template declares the fields a company must supply, the chart-of-
accounts seed, and the features switched on for that industry. Onboarding
validates a company profile against its template, maps legacy field names
onto template fields with a deterministic keyword mapper (the honest,
testable stand-in for an AI field-mapping assistant -- no model is called),
and is idempotent per company id. A small REST-style dispatcher exposes the
same operations as (method, path) -> (status, payload) so the service
boundary is unit-testable without a web framework.

All data is synthetic. No Intuit system, product, or customer is involved.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class VerticalTemplate:
    industry: str
    required_fields: tuple[str, ...]
    chart_of_accounts: tuple[str, ...]
    features: tuple[str, ...]
    version: int = 1


TEMPLATES: dict[str, VerticalTemplate] = {
    t.industry: t
    for t in (
        VerticalTemplate(
            "construction",
            ("company_name", "license_number", "job_costing_method"),
            ("work_in_progress", "retainage_receivable", "equipment_cost"),
            ("job_costing", "progress_billing", "retainage_tracking"),
        ),
        VerticalTemplate(
            "professional_services",
            ("company_name", "billing_rate_card", "utilization_target"),
            ("unbilled_receivables", "deferred_revenue", "contractor_cost"),
            ("time_tracking", "project_billing", "utilization_reports"),
        ),
        VerticalTemplate(
            "retail",
            ("company_name", "store_count", "inventory_method"),
            ("inventory_asset", "cost_of_goods_sold", "gift_card_liability"),
            ("inventory_tracking", "multi_store_reporting", "pos_sync"),
        ),
        VerticalTemplate(
            "manufacturing",
            ("company_name", "bom_depth", "costing_method"),
            ("raw_materials", "work_in_progress", "finished_goods"),
            ("bill_of_materials", "production_orders", "landed_cost"),
        ),
    )
}

# Legacy/foreign field names -> template field, by keyword. Deterministic
# stand-in for AI-assisted mapping: same input always yields same mapping,
# and unmapped fields are reported, never guessed silently.
_FIELD_KEYWORDS = {
    "company_name": ("company", "business_name", "legal_name", "org"),
    "license_number": ("license", "permit", "contractor_id"),
    "job_costing_method": ("job_cost", "costing"),
    "billing_rate_card": ("rate_card", "billing_rate", "rates"),
    "utilization_target": ("utilization", "billable_target"),
    "store_count": ("stores", "locations", "shop_count"),
    "inventory_method": ("inventory", "stock_method"),
    "bom_depth": ("bom", "bill_of_materials"),
    "costing_method": ("costing", "cost_method"),
}


def suggest_field_mapping(legacy_fields: list[str], industry: str) -> dict:
    """Map legacy field names onto the template's required fields."""
    template = TEMPLATES.get(industry)
    if template is None:
        raise ValueError(f"unknown industry vertical: {industry}")
    mapped: dict[str, str] = {}
    unmapped: list[str] = []
    for legacy in legacy_fields:
        key = legacy.strip().lower().replace(" ", "_").replace("-", "_")
        target = None
        for required in template.required_fields:
            if key == required or any(k in key for k in _FIELD_KEYWORDS.get(required, ())):
                target = required
                break
        if target is None or target in mapped.values():
            unmapped.append(legacy)
        else:
            mapped[legacy] = target
    missing = [f for f in template.required_fields if f not in mapped.values()]
    return {"mapped": mapped, "unmapped": unmapped, "missing_required": missing}


@dataclass
class OnboardedCompany:
    company_id: str
    industry: str
    profile: dict
    features: tuple[str, ...]
    chart_of_accounts: tuple[str, ...]
    template_version: int


@dataclass
class VerticalOnboardingService:
    """In-memory onboarding service; one record per company id."""

    companies: dict[str, OnboardedCompany] = field(default_factory=dict)

    def onboard(self, company_id: str, industry: str, profile: dict) -> OnboardedCompany:
        existing = self.companies.get(company_id)
        if existing is not None:
            if existing.industry != industry:
                raise ValueError(
                    f"company {company_id} already onboarded to {existing.industry}"
                )
            return existing  # idempotent replay, no duplicate record
        template = TEMPLATES.get(industry)
        if template is None:
            raise ValueError(f"unknown industry vertical: {industry}")
        missing = [f for f in template.required_fields
                   if profile.get(f) in (None, "", [])]
        if missing:
            raise ValueError(f"missing required fields for {industry}: {missing}")
        record = OnboardedCompany(
            company_id=company_id,
            industry=industry,
            profile=dict(profile),
            features=template.features,
            chart_of_accounts=template.chart_of_accounts,
            template_version=template.version,
        )
        self.companies[company_id] = record
        return record

    def feature_enabled(self, company_id: str, feature: str) -> bool:
        record = self.companies.get(company_id)
        return bool(record and feature in record.features)

    def handle(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        """REST-style dispatch: returns (status, payload), never raises."""
        parts = [p for p in path.split("/") if p]
        body = body or {}
        try:
            if method == "GET" and parts == ["verticals"]:
                return 200, {"verticals": sorted(TEMPLATES)}
            if method == "POST" and len(parts) == 3 and parts[0] == "verticals" and parts[2] == "onboard":
                record = self.onboard(body["company_id"], parts[1], body.get("profile", {}))
                return 201, {
                    "company_id": record.company_id,
                    "industry": record.industry,
                    "features": list(record.features),
                    "chart_of_accounts": list(record.chart_of_accounts),
                }
            if method == "POST" and len(parts) == 3 and parts[0] == "verticals" and parts[2] == "map-fields":
                return 200, suggest_field_mapping(body.get("fields", []), parts[1])
            if method == "GET" and len(parts) == 2 and parts[0] == "companies":
                record = self.companies.get(parts[1])
                if record is None:
                    return 404, {"error": f"company not found: {parts[1]}"}
                return 200, {"company_id": record.company_id, "industry": record.industry,
                             "features": list(record.features)}
            return 404, {"error": f"no route for {method} {path}"}
        except KeyError as exc:
            return 400, {"error": f"missing field: {exc.args[0]}"}
        except ValueError as exc:
            return 422, {"error": str(exc)}
