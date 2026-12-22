import numpy as np
import pytest

from cvbench.clinical_visual import (
    evaluate,
    image_metrics,
    kpi_rows,
    make_synthetic_study_images,
    mean_difference_z,
    qc_failures,
    quality_score,
    rows_to_csv,
)


def test_synthetic_set_shape_and_labels():
    images = make_synthetic_study_images()
    assert len(images) == 72  # 2 studies x 3 sites x 12
    assert sum(1 for i in images if i.usable_label) == 18


def test_metrics_on_flat_image():
    m = image_metrics(np.full((8, 8), 0.5))
    assert m["mean_brightness"] == pytest.approx(0.5)
    assert m["contrast_std"] == pytest.approx(0.0)
    assert m["sharpness"] == pytest.approx(0.0)
    assert "low_contrast" in qc_failures(m)
    assert "blurry" in qc_failures(m)


def test_metrics_rejects_bad_shape():
    with pytest.raises(ValueError):
        image_metrics(np.zeros((0, 0)))


def test_clean_images_pass_qc_and_defects_are_quarantined():
    images = make_synthetic_study_images()
    for img in images:
        failures = qc_failures(image_metrics(img.pixels))
        if img.usable_label:
            assert failures == [], img.image_id
        else:
            assert failures, img.image_id


def test_quality_score_bounds_and_ordering():
    images = make_synthetic_study_images()
    clean = [quality_score(image_metrics(i.pixels)) for i in images if i.usable_label]
    bad = [quality_score(image_metrics(i.pixels)) for i in images if not i.usable_label]
    assert all(0.0 < s < 1.0 for s in clean + bad)
    assert min(clean) > max(bad)


def test_evaluate_accuracy_is_perfect_on_seeded_set():
    result = evaluate(make_synthetic_study_images())
    assert result["tp"] + result["fn"] == 18
    assert result["accuracy"] == pytest.approx(1.0)


def test_kpi_rows_and_csv():
    rows = kpi_rows(make_synthetic_study_images())
    assert len(rows) == 6
    assert all(r["images"] == 12 for r in rows)
    assert all(r["qc_pass_rate"] == pytest.approx(0.25) for r in rows)
    csv_text = rows_to_csv(rows)
    assert csv_text.splitlines()[0].startswith("study_id,site_id,images")
    assert len(csv_text.strip().splitlines()) == 7
    assert rows_to_csv([]) == ""


def test_mean_difference_z():
    assert mean_difference_z([1.0, 2.0, 3.0], [1.0, 2.0, 3.0]) == pytest.approx(0.0)
    assert mean_difference_z([5.0, 6.0, 7.0], [1.0, 2.0, 3.0]) > 3.0
    with pytest.raises(ValueError):
        mean_difference_z([1.0], [1.0, 2.0])
