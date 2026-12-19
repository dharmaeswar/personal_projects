from emr_analytics.oncology_extraction_validation import (
    NOTES, deidentification_scan, extract_concepts, fitness_verdict,
    subgroup_performance, validate_dataset,
)


def test_extracts_diagnosis_stage_biomarker_treatment():
    out = extract_concepts(NOTES[0][2])
    assert out == {"diagnosis": "NSCLC", "stage": "IV",
                   "biomarker": "EGFR+", "treatment": "osimertinib"}


def test_negated_progression_not_extracted():
    assert "progression" not in extract_concepts("No evidence of progression.")
    assert extract_concepts("Imaging shows progression.")["progression"] == "yes"


def test_not_started_treatment_not_extracted():
    out = extract_concepts("Bladder cancer, stage II. PD-L1 high. Atezolizumab considered but not started.")
    assert "treatment" not in out and out["biomarker"] == "PD-L1high"


def test_dataset_validation_metrics():
    r = validate_dataset()
    assert r["n_notes"] == 9
    assert r["overall"]["precision"] == 1.0
    assert 0.85 <= r["overall"]["recall"] < 1.0  # N09 synonyms are missed
    assert set(r["per_concept"]) == {"diagnosis", "stage", "biomarker", "treatment", "progression"}


def test_validation_catches_a_broken_extractor():
    r = validate_dataset(extractor=lambda text: {})
    assert r["overall"]["recall"] == 0.0 and r["errors"]


def test_subgroup_slice_and_gap():
    s = subgroup_performance()
    assert "site_a" in s and "site_b" in s and 0.0 <= s["_recall_gap"] <= 1.0


def test_deidentification_scan_clean_and_dirty():
    assert deidentification_scan() == []
    dirty = [("X1", "site_a", "MRN: 12345, email a@b.com", {})]
    assert len(deidentification_scan(dirty)) == 2


def test_fitness_verdict_plain_words():
    v = fitness_verdict(validate_dataset())
    assert isinstance(v["fit_for_research_use"], bool) and v["summary"]
    strict = fitness_verdict(validate_dataset(), min_f1=1.01)
    assert strict["fit_for_research_use"] is False and "Not yet fit" in strict["summary"]
