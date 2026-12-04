"""Financing summaries: JSON, CSV and Markdown reports for the desk."""
from __future__ import annotations

import csv
import json
from pathlib import Path


def write_reports(output_dir: str | Path, *, carry: dict, margin: dict,
                  optimization: dict, borrow_curve: list[dict]) -> dict[str, Path]:
    """Write financing_summary.json, borrow_curve.csv and summary.md.

    Returns a mapping of report name -> path written.
    """
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    summary = {
        "carry_attribution_usd": carry,
        "margin_requirement_usd": margin["total"],
        "margin_by_symbol_usd": margin["by_symbol"],
        "optimized_annual_borrow_cost_usd": optimization["total_cost"],
        "unfilled_borrows_usd": optimization["unfilled"],
        "entity_usage_usd": optimization["entity_usage"],
    }
    json_path = out / "financing_summary.json"
    json_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    csv_path = out / "borrow_curve.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=["utilization", "fee_bps"])
        writer.writeheader()
        writer.writerows(borrow_curve)

    lines = ["# Securities Financing Summary", "",
             "## Cost of carry (USD, holding period)",
             f"- Funding: {carry['funding']:,.2f}",
             f"- Borrow fees: {carry['borrow_fee']:,.2f}",
             f"- Dividends: {carry['dividends']:,.2f}",
             f"- Rebate: {carry['rebate']:,.2f}",
             f"- FX: {carry['fx']:,.2f}",
             f"- **Total: {carry['total']:,.2f}**", "",
             "## Margin",
             f"- Total initial margin requirement: ${margin['total']:,.2f}", ""]
    for symbol, req in margin["by_symbol"].items():
        lines.append(f"- {symbol}: ${req:,.2f}")
    lines += ["", "## Optimized financing",
              f"- Annual borrow cost: ${optimization['total_cost']:,.2f}"]
    if optimization["unfilled"]:
        lines.append("- Unfilled borrows (no supply at any counterparty):")
        for symbol, amount in optimization["unfilled"].items():
            lines.append(f"  - {symbol}: ${amount:,.2f}")
    else:
        lines.append("- All borrows filled.")
    md_path = out / "summary.md"
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"json": json_path, "csv": csv_path, "markdown": md_path}
