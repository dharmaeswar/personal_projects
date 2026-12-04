#!/usr/bin/env python3
"""Run the bot-detection pipeline and write the report + dashboard."""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from botdetect import ai_misuse, pipeline

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    report, _records = pipeline.run()
    with open(os.path.join(HERE, "detection_report.json"), "w") as f:
        json.dump(report, f, indent=2)
    pipeline.store_results(
        os.path.join(HERE, "detection_results.db"), _records, report
    )
    text = pipeline.dashboard_text(report)
    with open(os.path.join(HERE, "dashboard_summary.txt"), "w") as f:
        f.write(text)
    print(text)

    print("AI-AGENT-WORKFLOW ABUSE (Notion addition)")
    ai_sessions = ai_misuse.generate_ai_sessions()
    ai_result = ai_misuse.evaluate_ai_sessions(ai_sessions)
    print("  sessions: %d (threshold %.2f)" % (len(ai_sessions), ai_misuse.DEFAULT_THRESHOLD))
    print("  precision %.3f | recall %.3f | F1 %.3f | ROC-AUC %.3f | FPR %.3f"
          % (ai_result["precision"], ai_result["recall"], ai_result["f1"],
             ai_result["roc_auc"], ai_result["false_positive_rate"]))
    print("  mean risk by segment:", ai_result["mean_risk_by_segment"])


if __name__ == "__main__":
    main()
