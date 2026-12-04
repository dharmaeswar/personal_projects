"""Demo: curate a small synthetic corpus into a training-ready split.

Builds 12 synthetic records (novel topics, an exact duplicate, a
near-duplicate, a too-short note, and an off-topic filler), scores each
for informativeness, and keeps the best 6 under a 0.25 minimum score.
Writes curation_demo_report.json next to this script and prints a summary.

Standard library only. Run: python3 run_curation_demo.py
"""
import json
import os

from llm_data_infra import curation

BUDGET = 6
MIN_SCORE = 0.25


def _para(topic: str, detail: str) -> str:
    text = f"{topic} {detail}"
    while len(text) < 260:
        text += f" {detail}"
    return text


CORPUS = [
    {"id": "rivers", "text": _para(
        "River hydrology.",
        "Seasonal flow rates depend on snowmelt timing, upstream rainfall, "
        "and reservoir releases that shape downstream sediment transport.")},
    {"id": "rivers-dup", "text": _para(
        "River hydrology.",
        "Seasonal flow rates depend on snowmelt timing, upstream rainfall, "
        "and reservoir releases that shape downstream sediment transport.")},
    {"id": "rivers-near", "text": _para(
        "River hydrology.",
        "Seasonal flow rates depend on snowmelt timing, upstream rainfall, "
        "and reservoir releases that shape downstream sediment transport.")
        + " Snowmelt timing drives the spring peak in most alpine basins."},
    {"id": "qubits", "text": _para(
        "Quantum error correction.",
        "Surface codes spread one logical qubit across many physical qubits "
        "so that local errors can be detected and corrected without "
        "collapsing the encoded state.")},
    {"id": "sourdough", "text": _para(
        "Sourdough baking.",
        "A mature starter, slow fermentation, and steam in the first minutes "
        "of baking produce an open crumb and a crisp caramelised crust.")},
    {"id": "tides", "text": _para(
        "Tidal energy.",
        "Lunar cycles drive predictable coastal currents that turbines can "
        "harvest, with output forecasts tied directly to tide tables.")},
    {"id": "short-note", "text": "tiny note."},
    {"id": "empty", "text": "   "},
    {"id": "glaciers", "text": _para(
        "Glacier retreat.",
        "Alpine glaciers lose mass when summer melt outpaces winter snow, "
        "a balance tracked with stakes, radar, and satellite altimetry.")},
    {"id": "bees", "text": _para(
        "Pollinator decline.",
        "Wild bee populations fall where forage is scarce and pesticide "
        "exposure is high, which lowers fruit set in nearby orchards.")},
    {"id": "sourdough-near", "text": _para(
        "Sourdough baking.",
        "A mature starter, slow fermentation, and steam in the first minutes "
        "of baking produce an open crumb and a crisp caramelised crust.")
        + " Steam keeps the crust soft while the loaf expands."},
    {"id": "compost", "text": _para(
        "Compost chemistry.",
        "A hot pile needs the right carbon to nitrogen ratio, moisture, and "
        "turning so microbes break material down without going anaerobic.")},
]


def main() -> None:
    result = curation.curate(CORPUS, budget=BUDGET, min_score=MIN_SCORE)
    here = os.path.dirname(os.path.abspath(__file__))
    report_path = os.path.join(here, "curation_demo_report.json")
    with open(report_path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2)
    summary = result["summary"]
    print(f"Curated {summary['kept']} of {summary['total']} records "
          f"(budget {BUDGET}, min score {MIN_SCORE}).")
    for kept in result["kept"]:
        print(f"  kept #{kept['rank']}: {kept['id']} (score {kept['score']})")
    for dropped in result["dropped"]:
        print(f"  dropped: {dropped['id']} — {dropped['reason']} "
              f"(score {dropped['score']})")
    print(f"Report written to {report_path}")


if __name__ == "__main__":
    main()
