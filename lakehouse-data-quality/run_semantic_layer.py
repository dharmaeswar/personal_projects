"""Run the semantic-layer demo and write its report.

Builds silver and gold from the seeded synthetic orders, registers the
default CP&I-style metric catalog, validates it against the tables,
computes every metric, and writes ``semantic_layer_report.txt`` next to
this script.
"""

from __future__ import annotations

from pathlib import Path

from lakehouse.data import generate_bronze, generate_customers, generate_products
from lakehouse.pipeline import build_gold, build_silver
from lakehouse.semantic_layer import SemanticLayer, default_catalog

HERE = Path(__file__).resolve().parent


def main() -> None:
    bronze = generate_bronze()
    silver, _quarantine = build_silver(
        bronze["orders"], generate_customers(), generate_products()
    )
    gold = build_gold(silver, generate_products())
    tables = {"silver_orders": silver, "daily_revenue": gold}
    layer = SemanticLayer(default_catalog())
    lines = layer.catalog_report(tables)
    (HERE / "semantic_layer_report.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
