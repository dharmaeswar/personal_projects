"""End-to-end observability pipeline: ingest -> dedup -> suppress -> correlate
-> SLO -> AIOps anomaly detection -> auto-remediation decision -> report.
"""
from __future__ import annotations

import json
from dataclasses import asdict

from .aiops import detect_anomalies
from .events import SERVICES, generate_events, generate_metric_series
from .processing import correlate, dedup, noise_report, suppress
from .remediation import decide
from .slo import burn_rate, slo_report
from .topology import enrich


def run(seed: int = 42, minutes: int = 240, slo_target_pct: float = 99.9) -> dict:
    """Run the full pipeline over a seeded stream and return the report."""
    events = generate_events(seed=seed, minutes=minutes)
    samples = generate_metric_series(seed=seed, minutes=minutes)
    raw_alerts = [e for e in events if e.kind == "alert"]

    deduped, _ = dedup(raw_alerts)
    kept, _ = suppress(deduped)
    incidents = correlate(kept)
    report = noise_report(raw_alerts, deduped, kept, incidents)

    anomalies = detect_anomalies(samples)
    decisions = decide(incidents, anomalies)

    slo_reports = {}
    burn_rates = {}
    for service in SERVICES:
        service_samples = [s for s in samples if s.service == service]
        slo_reports[service] = asdict(slo_report(service, service_samples, slo_target_pct))
        burn_rates[service] = burn_rate(service_samples, window_minutes=30, slo_target_pct=slo_target_pct)

    return {
        "seed": seed,
        "minutes": minutes,
        "events_total": len(events),
        "raw_alerts": report.raw_alerts,
        "after_dedup": report.after_dedup,
        "after_suppression": report.after_suppression,
        "duplicates_removed": report.duplicates_removed,
        "suppressed": report.suppressed,
        "noise_reduction_pct": report.noise_reduction_pct,
        "actionable_alert_rate_pct": report.actionable_alert_rate_pct,
        "correlation_effectiveness_pct": report.correlation_effectiveness_pct,
        "incidents": [asdict(i) for i in incidents],
        "anomalies_detected": len(anomalies),
        "anomalies": [asdict(a) for a in anomalies[:10]],
        "remediation_fired": [asdict(a) for a in decisions.fired],
        "remediation_skipped": decisions.skipped,
        "slo": slo_reports,
        "burn_rate_30m": burn_rates,
        "sample_enriched_event": enrich(events[0]) if events else None,
    }


def main() -> None:
    result = run()
    print(f"Events: {result['events_total']} total, {result['raw_alerts']} raw alerts")
    print(f"Dedup removed {result['duplicates_removed']}; suppression removed {result['suppressed']}")
    print(f"Noise reduction: {result['noise_reduction_pct']}% "
          f"({result['raw_alerts']} -> {result['after_suppression']} alerts)")
    print(f"Actionable-alert rate: {result['actionable_alert_rate_pct']}%")
    print(f"Incidents: {len(result['incidents'])} "
          f"(multi-service correlation: {result['correlation_effectiveness_pct']}%)")
    for incident in result["incidents"]:
        print(f"  {incident['incident_id']}: {incident['summary']} "
              f"[{incident['severity']}, owner {incident['owner']}]")
    print(f"Anomalies detected: {result['anomalies_detected']}")
    print(f"Auto-remediation fired: {len(result['remediation_fired'])}")
    for action in result["remediation_fired"]:
        print(f"  {action['incident_id']}: {action['action']} on {action['service']} ({action['reason']})")
    for service, slo in result["slo"].items():
        flag = "BUDGET EXHAUSTED" if slo["budget_exhausted"] else "within budget"
        print(f"  SLO {service}: {slo['availability_pct']}% avail vs "
              f"{slo['slo_target_pct']}% target — {flag}")
    with open("observability_report.json", "w") as f:
        json.dump(result, f, indent=2)
    print("Report written to observability_report.json")


if __name__ == "__main__":
    main()
