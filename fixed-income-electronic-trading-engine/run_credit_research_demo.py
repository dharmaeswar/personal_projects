"""Demo: credit research analytics + grounded retrieval brief.

Seeded synthetic data only. Run from the project root:

    python run_credit_research_demo.py
"""

from fi_trading.credit_research import relative_value, seed_credit_universe
from fi_trading.research_retrieval import (
    RetrievalIndex,
    build_brief,
    seed_research_notes,
)


def main() -> None:
    universe = seed_credit_universe()
    print("Credit spread research (synthetic seeded data, bps)")
    print("=" * 60)
    for series in universe:
        print(
            f"{series.symbol:12s} latest {series.latest():6.1f}  "
            f"change {series.change_bps():+6.1f}  "
            f"z-score {series.change_zscore():+5.2f}  "
            f"stress {'YES' if series.stress_flag() else 'no'}"
        )
    print()
    print("Relative value vs sector peers")
    print("-" * 60)
    for series in universe:
        peers = [s for s in universe if s.sector == series.sector and s.symbol != series.symbol]
        result = relative_value(series, peers)
        print(
            f"{result['symbol']:12s} spread {result['spread_bps']:6.1f}  "
            f"peer median {result['peer_median_bps']:6.1f}  "
            f"gap {result['gap_bps']:+7.2f}  {result['label']}"
        )
    print()
    print("Grounded research brief (retrieval over seeded notes)")
    print("-" * 60)
    index = RetrievalIndex(seed_research_notes())
    question = "high yield energy spreads stress liquidity"
    brief, results = build_brief(index, question)
    print(f"Question: {question}")
    for note, score in results:
        print(f"  retrieved {note.note_id} score {score:.3f}: {note.title}")
    if brief.insufficient_evidence:
        print("  Insufficient evidence in the retrieved notes.")
    else:
        for claim in brief.claims:
            print(f"  - {claim['text']} [{claim['citation']}]")
        retrieved_ids = {note.note_id for note, _ in results}
        print(f"  All claims cited from retrieved notes: {brief.validate(retrieved_ids)}")


if __name__ == "__main__":
    main()
