"""Plain-language summary report for non-technical audiences.

Turns the pipeline results into a short text summary: which model won,
how far off its predictions are, which segment of the book costs the
most, and what the numbers do not prove. Written for underwriters and
business partners, not for other modelers.
"""

from __future__ import annotations


def build_summary(results: dict) -> str:
    """Render the results dict from ``run_demo`` as readable text."""
    lines = [
        "Insurance Loss-Cost Modeling — Summary",
        "=" * 42,
        "",
        f"Policies scored: {results.get('n_test', 'n/a')} (test year {results.get('test_year', 'n/a')})",
        f"Best model (lowest test RMSE): {results.get('best_model', 'n/a')}",
        "",
        "Test-set error by model (RMSE, dollars of loss cost):",
    ]
    for name, metrics in results.get("models", {}).items():
        lines.append(
            f"  - {name}: RMSE ${metrics['rmse']:,.0f}, MAE ${metrics['mae']:,.0f}, "
            f"Gini {metrics['gini']:.3f}, top-decile lift {metrics['lift_top_decile']:.2f}x"
        )
    lines.append("")
    lines.append("Risk segments (k-means, cheapest to most expensive):")
    for row in results.get("segments", []):
        lines.append(
            f"  - Segment {row['segment']}: {row['policies']} policies, "
            f"average loss cost ${row['avg_loss_cost']:,.0f}"
        )
    lines.append("")
    lines.append("What this does not prove:")
    lines.append("  - The data is synthetic; no conclusion here applies to a real book.")
    lines.append("  - A good test RMSE on one year does not guarantee next-year pricing.")
    lines.append("  - Segment averages describe the synthetic book, not real customers.")
    return "\n".join(lines) + "\n"
