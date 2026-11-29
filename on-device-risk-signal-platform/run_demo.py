"""Demo: generate synthetic on-device risk signals, validate the data, and
evaluate the risk scorer — the full self-service platform flow end to end.
"""

from risk_platform import build_report, generate_events, write_reports


def main() -> None:
    baseline = generate_events(2000, seed=7)
    current = generate_events(2000, seed=42)
    report = build_report(current, baseline=baseline, threshold=0.5)
    write_reports(report, "platform_report.json", "platform_report.txt")
    print(f"Data quality gate: {'PASS' if report['data_quality']['gate_passed'] else 'FAIL'}")
    ev = report["model_evaluation"]
    print(f"Events: {ev['n_events']} ({ev['fraud_count']} fraud), ROC-AUC: {ev['roc_auc']}")
    conf = ev["confusion"]
    print(
        f"Threshold {conf['threshold']}: precision {conf['precision']}, "
        f"recall {conf['recall']}, F1 {conf['f1']}"
    )


if __name__ == "__main__":
    main()
