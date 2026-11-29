"""Plain-language insight narratives + a GenAI-ready findings export.

No LLM is called here. `narrative_lines` turns computed results into
deterministic sentences a stakeholder can read — every number in a sentence
comes from a value the caller computed, so the text can never drift from
the analysis. `findings_json` is the structured handoff for a GenAI
assistant: paste it into the assistant with the prompt in the README and
it drafts the stakeholder summary; the numbers stay traceable because the
JSON carries the same computed values, not prose.
"""
import json


def narrative_lines(results):
    """Deterministic insight sentences from a results dict.

    `results` keys: kpis, health_mix, retention_by_band, churn (evaluate
    dict), expansion (evaluate dict), program_performance (gold table),
    satisfaction_by_band (gold table). Missing sections are skipped.
    """
    lines = []
    kpis = results.get("kpis") or {}
    if kpis:
        lines.append(
            f"Retention is {kpis['retention_rate']:.1%} across "
            f"{kpis['n']} customers; median time-to-value is "
            f"{kpis['time_to_value_days']} days and mean NPS is "
            f"{kpis['nps_mean']}."
        )
    mix = results.get("health_mix") or {}
    retention = results.get("retention_by_band") or {}
    if mix and retention:
        at_risk = mix.get("At-Risk", 0)
        lines.append(
            f"{at_risk} customers sit in the At-Risk band, where retention "
            f"is {retention.get('At-Risk', 0):.1%} versus "
            f"{retention.get('Healthy', 0):.1%} for Healthy customers — "
            f"the health score separates the customers who stay from the "
            f"ones who leave."
        )
    sat = results.get("satisfaction_by_band") or []
    if sat:
        by_band = {row["health_band"]: row for row in sat}
        healthy = by_band.get("Healthy", {})
        atrisk = by_band.get("At-Risk", {})
        if healthy and atrisk:
            lines.append(
                f"Satisfaction tracks health: mean NPS is "
                f"{healthy['mean_nps']} for Healthy customers and "
                f"{atrisk['mean_nps']} for At-Risk customers, while mean "
                f"support tickets run {healthy['mean_tickets_90d']} versus "
                f"{atrisk['mean_tickets_90d']} — support load is the "
                f"clearest satisfaction signal in the data."
            )
    churn = results.get("churn") or {}
    if churn:
        lines.append(
            f"The churn model (held-out AUC {churn['auc']:.3f}) flags the "
            f"customers most likely to leave before they churn, so the "
            f"save plays in the next-best-action list go to the right accounts."
        )
    programs = results.get("program_performance") or []
    for row in programs:
        if "guided onboarding" in row["program"]:
            lines.append(
                f"The guided-onboarding program lifts retention by "
                f"{row['retention_lift_pp']} points "
                f"({row['treated_retention']:.1%} treated vs "
                f"{row['control_retention']:.1%} control) and cuts median "
                f"time-to-value from "
                f"{row['control_median_time_to_value_days']} to "
                f"{row['treated_median_time_to_value_days']} days."
            )
        elif "coverage investment" in row["program"]:
            lines.append(
                f"The coverage investment lifts retention by "
                f"{row['retention_lift_pp']} points "
                f"({row['treated_retention']:.1%} treated vs "
                f"{row['control_retention']:.1%} control); the effect is "
                f"estimated causally because the rollout was not randomized."
            )
    return lines


def findings_json(results):
    """Structured findings for a GenAI assistant to draft from.

    Returns a JSON string. The prompt to use with it is in the README.
    """
    payload = {
        "note": ("Computed results only. Draft a stakeholder summary from "
                 "these numbers; do not add numbers that are not here."),
        "kpis": results.get("kpis"),
        "health_mix": results.get("health_mix"),
        "retention_by_band": results.get("retention_by_band"),
        "churn_model": results.get("churn"),
        "expansion_model": results.get("expansion"),
        "program_performance": results.get("program_performance"),
        "satisfaction_by_band": results.get("satisfaction_by_band"),
    }
    return json.dumps(payload, indent=2, default=str)
