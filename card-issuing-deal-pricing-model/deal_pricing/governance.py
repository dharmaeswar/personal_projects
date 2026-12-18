"""Interchange governance and deal-strategy decision support.

Synthetic, deterministic. Scores interchange initiatives on opportunity,
trade-offs and alignment; forecasts volume/revenue impact; assesses
stakeholder impact by partner team; and runs a governance cadence over
risk/compliance actions (owner, due date, overdue flag) so regional
practices stay consistent. Invented example data only; not any network's
real interchange schedule or governance process.
"""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

CENT = Decimal("0.01")

def money(v):
    return Decimal(str(v)).quantize(CENT, rounding=ROUND_HALF_UP)

PARTNER_TEAMS = ("Pricing", "Sales", "Product", "Finance", "Legal",
                 "Government Engagement", "Rules", "Risk", "Client Services")

@dataclass(frozen=True)
class Initiative:
    name: str
    region: str
    annual_volume: Decimal        # TPV affected, USD
    interchange_delta_bps: Decimal  # proposed change, bps of volume
    implementation_cost: Decimal
    alignment_score: Decimal      # 0-10 vs business objectives
    risk_score: Decimal           # 0-10, higher = riskier

    def __post_init__(self):
        if self.annual_volume < 0:
            raise ValueError("annual_volume must not be negative")
        for label, v in (("alignment_score", self.alignment_score),
                         ("risk_score", self.risk_score)):
            if not (Decimal("0") <= v <= Decimal("10")):
                raise ValueError(f"{label} must be 0-10")

def forecast_impact(init: Initiative, volume_growth=Decimal("0")):
    """Annual revenue impact of the interchange delta, with growth scenario."""
    volume = init.annual_volume * (1 + volume_growth)
    gross = money(volume * init.interchange_delta_bps / Decimal(10000))
    net = money(gross - init.implementation_cost)
    return {"name": init.name, "region": init.region,
            "volume": money(volume), "gross_impact": gross,
            "implementation_cost": money(init.implementation_cost),
            "net_impact": net}

def score_initiative(init: Initiative):
    """Rank score: net impact scaled, plus alignment, minus risk penalty."""
    impact = forecast_impact(init)
    impact_points = impact["net_impact"] / Decimal("100000")  # per $100k
    score = impact_points + init.alignment_score - init.risk_score
    decision = "advance" if score > 0 and init.risk_score < 8 else "hold"
    return {"name": init.name, "score": score.quantize(Decimal("0.01")),
            "net_impact": impact["net_impact"], "decision": decision}

def stakeholder_impact(init: Initiative, affected_teams):
    """Validate partner teams and flag Legal/Risk/GovEng review need."""
    unknown = [t for t in affected_teams if t not in PARTNER_TEAMS]
    if unknown:
        raise ValueError(f"unknown partner teams: {unknown}")
    review = [t for t in affected_teams
              if t in ("Legal", "Risk", "Government Engagement", "Rules")]
    return {"name": init.name, "teams": list(affected_teams),
            "governance_review_required": bool(review),
            "review_teams": review}

@dataclass(frozen=True)
class GovernanceAction:
    title: str
    region: str
    owner_team: str
    due: date
    status: str = "open"          # open | done

    def __post_init__(self):
        if self.owner_team not in PARTNER_TEAMS:
            raise ValueError(f"unknown owner team: {self.owner_team}")
        if self.status not in ("open", "done"):
            raise ValueError("status must be open or done")

def governance_cadence(actions, as_of: date):
    """Overdue open actions, ranked by days overdue; per-region counts."""
    overdue = []
    by_region = {}
    for a in actions:
        by_region.setdefault(a.region, {"open": 0, "overdue": 0, "done": 0})
        if a.status == "done":
            by_region[a.region]["done"] += 1
            continue
        by_region[a.region]["open"] += 1
        if a.due < as_of:
            by_region[a.region]["overdue"] += 1
            overdue.append({"title": a.title, "region": a.region,
                            "owner_team": a.owner_team,
                            "days_overdue": (as_of - a.due).days})
    overdue.sort(key=lambda r: -r["days_overdue"])
    return {"as_of": as_of.isoformat(), "overdue": overdue,
            "by_region": by_region}

def governance_report(initiatives, actions, as_of: date) -> str:
    lines = ["Interchange governance and deal strategy — decision pack",
             f"As of {as_of.isoformat()} (synthetic example data)", ""]
    for init in initiatives:
        s = score_initiative(init)
        lines.append(f"- {init.name} [{init.region}]: net impact "
                     f"${s['net_impact']:,}, score {s['score']}, "
                     f"recommendation: {s['decision']}")
    cadence = governance_cadence(actions, as_of)
    lines.append("")
    lines.append(f"Overdue governance actions: {len(cadence['overdue'])}")
    for row in cadence["overdue"]:
        lines.append(f"- {row['title']} [{row['region']}, {row['owner_team']}] "
                     f"{row['days_overdue']} days overdue")
    return "\n".join(lines) + "\n"
