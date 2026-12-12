"""Forward-deployed implementation toolkit (added Dec 2026).

Models the customer-implementation work of a forward deployed engineer on
top of the referral workflow service, using only synthetic data:

- Referral packet completeness: before a referral goes to a specialist or
  payer, check the packet against per-specialty required documents/fields,
  report exactly what is missing, who owns fixing it, and a readiness
  score -- so incomplete paperwork is caught before it stalls a patient.
- Workflow discovery: score a customer's manual steps as automation
  candidates (volume x minutes x error rate), and flag steps that should
  be *improved before* they are automated (high rework), instead of
  replicating a broken process.
- Implementation spec: render an up-to-date architecture / implementation
  spec (Markdown) from a customer configuration -- systems, API endpoints,
  data flows, open questions, and a phased rollout checklist -- the
  document an FDE keeps current through discovery and go-live.

No network, no real customer or patient data; patient references are
opaque synthetic IDs.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Required packet items per specialty: (item, owner who supplies it).
SPECIALTY_REQUIREMENTS: dict[str, list[tuple[str, str]]] = {
    "cardiology": [
        ("referral_order", "referring_provider"),
        ("recent_ecg", "referring_provider"),
        ("medication_list", "referring_provider"),
        ("insurance_card", "patient"),
        ("prior_authorization", "payer"),
    ],
    "orthopedics": [
        ("referral_order", "referring_provider"),
        ("imaging_report", "referring_provider"),
        ("insurance_card", "patient"),
        ("prior_authorization", "payer"),
    ],
    "general": [
        ("referral_order", "referring_provider"),
        ("insurance_card", "patient"),
    ],
}


@dataclass
class PacketReport:
    patient_ref: str
    specialty: str
    present: list[str]
    missing: list[tuple[str, str]]  # (item, owner)
    readiness: float  # 0.0 .. 1.0

    @property
    def ready_to_send(self) -> bool:
        return not self.missing

    def next_actions(self) -> list[str]:
        return [f"Request {item} from {owner}" for item, owner in self.missing]


def check_referral_packet(
    patient_ref: str, specialty: str, documents: list[str]
) -> PacketReport:
    """Check a referral packet for completeness before it is sent."""
    if not patient_ref.startswith("PAT-"):
        raise ValueError("patient_ref must be an opaque synthetic PAT-#### id")
    required = SPECIALTY_REQUIREMENTS.get(specialty.lower(), SPECIALTY_REQUIREMENTS["general"])
    have = {d.strip().lower() for d in documents}
    present = [item for item, _ in required if item in have]
    missing = [(item, owner) for item, owner in required if item not in have]
    readiness = len(present) / len(required) if required else 1.0
    return PacketReport(patient_ref, specialty.lower(), present, missing, round(readiness, 3))


@dataclass
class ManualStep:
    name: str
    weekly_volume: int
    minutes_each: float
    error_rate: float  # 0.0 .. 1.0, share needing rework
    owner: str = "operations"

    def weekly_hours(self) -> float:
        return self.weekly_volume * self.minutes_each / 60.0

    def automation_score(self) -> float:
        """Weekly hours at stake, weighted up by rework (errors cost more)."""
        return round(self.weekly_hours() * (1.0 + self.error_rate), 3)

    @property
    def improve_before_automating(self) -> bool:
        # A step that mostly produces rework should be redesigned first;
        # automating it as-is just makes the broken process faster.
        return self.error_rate >= 0.25


def rank_automation_candidates(steps: list[ManualStep]) -> list[dict]:
    """Rank discovery findings: biggest weekly win first, with flags."""
    ranked = sorted(steps, key=lambda s: s.automation_score(), reverse=True)
    return [
        {
            "step": s.name,
            "owner": s.owner,
            "weekly_hours": round(s.weekly_hours(), 2),
            "automation_score": s.automation_score(),
            "recommendation": (
                "improve workflow first, then automate"
                if s.improve_before_automating
                else "automate as designed"
            ),
        }
        for s in ranked
    ]


@dataclass
class CustomerConfig:
    customer: str
    systems: list[str] = field(default_factory=list)       # e.g. EHR, fax inbox
    api_endpoints: list[str] = field(default_factory=list)  # e.g. POST /referrals
    data_flows: list[str] = field(default_factory=list)
    open_questions: list[str] = field(default_factory=list)


ROLLOUT_PHASES = [
    "Discovery: map current workflow, confirm pain points with operators",
    "Spec review: architecture doc signed off with customer stakeholders",
    "Build: configure reusable workflow modules against customer systems",
    "Pilot: run on one specialty / site, measure packet readiness and cycle time",
    "Go-live: phased rollout, training, and weekly follow-up with account owner",
]


def render_implementation_spec(config: CustomerConfig, candidates: list[dict]) -> str:
    """Render the living implementation spec an FDE maintains per customer."""
    lines = [f"# Implementation Spec — {config.customer}", "", "## Systems"]
    lines += [f"- {s}" for s in config.systems] or ["- (to confirm in discovery)"]
    lines += ["", "## API endpoints"]
    lines += [f"- `{e}`" for e in config.api_endpoints] or ["- (none yet)"]
    lines += ["", "## Data flows"]
    lines += [f"- {f}" for f in config.data_flows] or ["- (to map)"]
    lines += ["", "## Automation candidates (ranked)"]
    for c in candidates:
        lines.append(
            f"- {c['step']}: {c['weekly_hours']} hrs/week, owner {c['owner']} — {c['recommendation']}"
        )
    if not candidates:
        lines.append("- (discovery not run yet)")
    lines += ["", "## Rollout checklist"]
    lines += [f"- [ ] {p}" for p in ROLLOUT_PHASES]
    lines += ["", "## Open questions"]
    lines += [f"- {q}" for q in config.open_questions] or ["- None"]
    return "\n".join(lines) + "\n"
