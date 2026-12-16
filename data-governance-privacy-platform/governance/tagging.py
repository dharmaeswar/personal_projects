"""Synthetic web-analytics tagging validation (no vendor SDKs).

Models a tag plan: expected events per page, required properties,
consent gating, and conversion-pixel checks. Validates captured
synthetic events against the plan and reports defects.
"""
from dataclasses import dataclass, field

@dataclass
class TagRule:
    event: str
    page: str
    required: tuple = ()
    consent_category: str = "analytics"
    conversion: bool = False

@dataclass
class CapturedEvent:
    event: str
    page: str
    properties: dict = field(default_factory=dict)
    consent: dict = field(default_factory=dict)

def validate(plan, captured):
    defects = []
    by_key = {}
    for c in captured:
        by_key.setdefault((c.page, c.event), []).append(c)
    for rule in plan:
        hits = by_key.get((rule.page, rule.event), [])
        if not hits:
            defects.append(f"missing:{rule.page}:{rule.event}")
            continue
        for hit in hits:
            if not hit.consent.get(rule.consent_category, False):
                defects.append(f"consent:{rule.page}:{rule.event}")
            for prop in rule.required:
                if prop not in hit.properties or hit.properties[prop] in (None, ""):
                    defects.append(f"property:{rule.page}:{rule.event}:{prop}")
        if rule.conversion and len(hits) > 1:
            defects.append(f"duplicate-conversion:{rule.page}:{rule.event}")
    planned = {(r.page, r.event) for r in plan}
    for c in captured:
        if (c.page, c.event) not in planned:
            defects.append(f"unplanned:{c.page}:{c.event}")
    return sorted(defects)

def kpi_report(plan, captured):
    defects = validate(plan, captured)
    return {"planned": len(plan), "captured": len(captured),
            "defects": len(defects), "pass_rate": round(1 - len(defects)/max(len(plan),1), 4),
            "detail": defects}
