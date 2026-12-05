"""Static data visualization: summary tables and text charts.

The JD asks for expertise in static data visualization. This module
renders the pipeline results as plain-text summary tables and ASCII
bar charts plus machine-readable CSV/JSON, so a reviewer can read the
story without a charting library installed.
"""

import csv
import io


def bar_chart(pairs, width=40):
    """ASCII bar chart from (label, value) pairs."""
    if not pairs:
        return ""
    top = max(v for _, v in pairs)
    lines = []
    for label, value in pairs:
        bar = "#" * (round(value / top * width) if top else 0)
        lines.append(f"{label:<22} {bar} {value}")
    return "\n".join(lines)


def summary_table(loss_ratio_rows):
    """Text table of loss ratio by product."""
    lines = ["Product | Claims | Paid ($) | Premiums ($) | Loss ratio",
             "-" * 62]
    for row in loss_ratio_rows:
        lines.append(
            f"{row['product']:<8}| {row['claims_filed']:<7}| "
            f"{row['claims_paid']:<9.2f}| "
            f"{row['premiums_collected']:<13.2f}| {row['loss_ratio']}")
    return "\n".join(lines)


def loss_ratio_csv(loss_ratio_rows):
    buf = io.StringIO()
    writer = csv.DictWriter(
        buf, fieldnames=["product", "claims_filed", "claims_paid",
                         "premiums_collected", "loss_ratio"])
    writer.writeheader()
    writer.writerows(loss_ratio_rows)
    return buf.getvalue()


def render_report(analysis, explanations):
    grounded = sum(1 for e in explanations if e["grounded"])
    chart = bar_chart(
        [(r["product"], r["claims_paid"])
         for r in analysis["loss_ratio_by_product"]])
    lines = [
        "GENAI INSURANCE ANALYTICS PIPELINE — REPORT",
        f"Claims analyzed: {analysis['row_count']}",
        f"Average claim duration: {analysis['avg_duration_days']} days",
        f"Average claim amount: ${analysis['avg_amount']:.2f}",
        f"Approval rate: {analysis['approval_rate']:.1%}",
        "",
        "LOSS RATIO BY PRODUCT",
        summary_table(analysis["loss_ratio_by_product"]),
        "",
        "CLAIMS PAID BY PRODUCT",
        chart,
        "",
        "DURATION REGRESSION ON AMOUNT",
        f"slope={analysis['duration_regression_on_amount']['slope']}, "
        f"intercept={analysis['duration_regression_on_amount']['intercept']}, "
        f"R2={analysis['duration_regression_on_amount']['r2']}",
        "",
        "FEATURE RANKING (correlation with duration)",
    ]
    for feat in analysis["feature_ranking"]:
        lines.append(
            f"  {feat['feature']}: {feat['correlation_with_duration']}")
    lines += [
        "",
        "CLAIM SEGMENTS (k-means, k=3, amount x duration)",
        f"cluster sizes: {analysis['claim_segments']['cluster_sizes']}",
        "",
        "GENAI EXPLANATIONS",
        f"{grounded}/{len(explanations)} explanations grounded "
        f"(every cited number appears in the source facts)",
        "",
        "RECONCILIATION",
    ]
    for name, ok in analysis["reconciliation"].items():
        lines.append(f"  {name}: {'PASS' if ok else 'FAIL'}")
    return "\n".join(lines) + "\n"
