"""Tests for greedy informativeness-based curation (curation.py)."""
import pytest

from llm_data_infra import curation


def _long(text: str) -> str:
    """Pad a sentence into the preferred length band (>= 200 chars)."""
    while len(text) < 250:
        text += " " + text
    return text


def test_novelty_unseen_is_one_and_repeat_is_zero():
    text = _long("The quick brown fox jumps over the lazy dog near the river bank.")
    assert curation.novelty_score(text, set()) == pytest.approx(1.0)
    assert curation.novelty_score(text, curation.ngrams(text)) == pytest.approx(0.0)


def test_novelty_short_text_scores_zero():
    assert curation.novelty_score("hi there", set()) == 0.0


def test_length_score_band_and_taper():
    assert curation.length_score("x" * 500) == pytest.approx(1.0)
    assert curation.length_score("x" * 10) == pytest.approx(0.0)
    assert curation.length_score("x" * 100_000) == pytest.approx(0.0)
    mid = curation.length_score("x" * 105)
    assert 0.0 < mid < 1.0


def test_curate_drops_exact_duplicates():
    text = _long("A distinct training paragraph about river hydrology and flow rates.")
    result = curation.curate(
        [{"id": "a", "text": text}, {"id": "b", "text": text}], budget=5
    )
    assert [k["id"] for k in result["kept"]] == ["a"]
    assert result["summary"]["duplicates"] == 1
    assert result["dropped"][0]["reason"] == "duplicate"


def test_curate_respects_budget_and_ranks_by_score():
    novel = _long("Quantum error correction with surface codes and logical qubits.")
    other = _long("Baking sourdough bread requires patience starter feeding and steam.")
    result = curation.curate(
        [{"id": "n", "text": novel}, {"id": "o", "text": other}], budget=1
    )
    assert len(result["kept"]) == 1
    assert result["kept"][0]["rank"] == 1
    assert result["summary"]["over_budget"] == 1


def test_curate_greedy_prefers_novel_over_near_duplicate():
    base = _long("Photosynthesis converts sunlight water and carbon dioxide into glucose.")
    near_dup = base + " Photosynthesis converts sunlight water and carbon dioxide."
    fresh = _long("Tidal energy harnesses lunar cycles to drive coastal turbines.")
    result = curation.curate(
        [
            {"id": "base", "text": base},
            {"id": "near", "text": near_dup},
            {"id": "fresh", "text": fresh},
        ],
        budget=2,
    )
    kept_ids = [k["id"] for k in result["kept"]]
    assert kept_ids == ["base", "fresh"]
    assert result["dropped"][0]["id"] == "near"


def test_curate_min_score_filters_short_records():
    result = curation.curate(
        [{"id": "short", "text": "tiny note."}], budget=5, min_score=0.5
    )
    assert result["kept"] == []
    assert result["dropped"][0]["reason"] == "below minimum score"


def test_curate_is_deterministic():
    records = [
        {"id": str(i), "text": _long(f"Topic {i} discusses training data quality and model evaluation.")}
        for i in range(6)
    ]
    first = curation.curate(records, budget=3)
    second = curation.curate(records, budget=3)
    assert first == second


def test_curate_rejects_bad_budget_and_min_score():
    with pytest.raises(ValueError):
        curation.curate([], budget=-1)
    with pytest.raises(ValueError):
        curation.curate([], budget=1, min_score=1.5)


def test_curate_report_is_valid_json():
    import json

    text = _long("A report-ready paragraph on dataset lineage and audit trails.")
    parsed = json.loads(curation.curate_report([{"id": "r", "text": text}], budget=1))
    assert parsed["summary"]["kept"] == 1
