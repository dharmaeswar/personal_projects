"""Clinical visual-analytics QC on seeded synthetic study images.

Added Dec 22, 2026 for an AbbVie Data Scientist (Computer Vision &
Machine Learning) application. Models the analytics shape of that role:
image-quality metrics, data-integrity quarantine before analysis,
study/site KPIs for visual review, a simple ML-style quality score with
confusion-matrix evaluation, and Tableau-ready summary rows.

All images are synthetic NumPy arrays. No real patient, trial, or AbbVie
data is used, and this is not a clinical or production system.
"""

from __future__ import annotations

import csv
import io
import math
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class StudyImage:
    study_id: str
    site_id: str
    image_id: str
    pixels: np.ndarray  # grayscale, values in [0, 1]
    usable_label: bool  # seeded ground truth for evaluation only


def make_synthetic_study_images(seed: int = 7, per_site: int = 12) -> list[StudyImage]:
    """Seeded synthetic images: clean, dark, blurry and saturated variants."""
    rng = np.random.default_rng(seed)
    images: list[StudyImage] = []
    for study in ("STUDY-A", "STUDY-B"):
        for site in ("SITE-01", "SITE-02", "SITE-03"):
            for i in range(per_site):
                base = rng.normal(0.55, 0.12, size=(32, 32))
                # A bright blob gives the image real structure / sharpness.
                yy, xx = np.mgrid[0:32, 0:32]
                base = base + 0.35 * np.exp(-(((xx - 16) ** 2 + (yy - 16) ** 2) / 40.0))
                kind = i % 4
                if kind == 0:
                    pixels, usable = np.clip(base, 0, 1), True
                elif kind == 1:  # too dark
                    pixels, usable = np.clip(base * 0.25, 0, 1), False
                elif kind == 2:  # blurry: heavy local averaging kills sharpness
                    padded = np.pad(base, 2, mode="edge")
                    blur = sum(
                        padded[dy:dy + 32, dx:dx + 32]
                        for dy in range(5) for dx in range(5)
                    ) / 25.0
                    pixels, usable = np.clip(blur, 0, 1), False
                else:  # saturated / overexposed
                    pixels, usable = np.clip(base + 0.65, 0, 1), False
                images.append(StudyImage(study, site, f"{site}-{i:02d}", pixels, usable))
    return images


def image_metrics(pixels: np.ndarray) -> dict[str, float]:
    """Brightness, contrast, Laplacian sharpness and saturation fraction."""
    p = np.asarray(pixels, dtype=float)
    if p.ndim != 2 or p.size == 0:
        raise ValueError("pixels must be a non-empty 2-D array")
    lap = (
        -4.0 * p[1:-1, 1:-1] + p[:-2, 1:-1] + p[2:, 1:-1]
        + p[1:-1, :-2] + p[1:-1, 2:]
    )
    return {
        "mean_brightness": float(p.mean()),
        "contrast_std": float(p.std()),
        "sharpness": float(lap.var()) if lap.size else 0.0,
        "saturated_fraction": float((p >= 0.99).mean()),
    }


# Fit-for-purpose QC thresholds, stated explicitly so they can be audited.
QC_RULES = {
    "too_dark": lambda m: m["mean_brightness"] < 0.25,
    "too_bright": lambda m: m["mean_brightness"] > 0.85,
    "low_contrast": lambda m: m["contrast_std"] < 0.04,
    "blurry": lambda m: m["sharpness"] < 0.005,
    "saturated": lambda m: m["saturated_fraction"] > 0.20,
}


def qc_failures(metrics: dict[str, float]) -> list[str]:
    """Named rules an image fails; empty list means it passes QC."""
    return [name for name, rule in QC_RULES.items() if rule(metrics)]


def quality_score(metrics: dict[str, float]) -> float:
    """Logistic ML-style score in (0, 1) from standardized quality metrics."""
    z = (
        -2.0
        + 1.5 * math.log10(max(metrics["sharpness"], 1e-9) * 1000.0)
        + 8.0 * metrics["contrast_std"]
        - 6.0 * metrics["saturated_fraction"]
        - 10.0 * abs(metrics["mean_brightness"] - 0.55)
    )
    return 1.0 / (1.0 + math.exp(-z))


def evaluate(images: list[StudyImage], threshold: float = 0.5) -> dict[str, float]:
    """Confusion counts and accuracy of the score vs seeded usable labels."""
    tp = fp = tn = fn = 0
    for img in images:
        predicted = quality_score(image_metrics(img.pixels)) >= threshold
        if predicted and img.usable_label:
            tp += 1
        elif predicted and not img.usable_label:
            fp += 1
        elif not predicted and not img.usable_label:
            tn += 1
        else:
            fn += 1
    total = tp + fp + tn + fn
    return {
        "tp": tp, "fp": fp, "tn": tn, "fn": fn,
        "accuracy": (tp + tn) / total if total else 0.0,
    }


def kpi_rows(images: list[StudyImage]) -> list[dict[str, object]]:
    """Tableau-ready KPI rows: one per study/site, QC pass rate and means."""
    groups: dict[tuple[str, str], list[StudyImage]] = {}
    for img in images:
        groups.setdefault((img.study_id, img.site_id), []).append(img)
    rows: list[dict[str, object]] = []
    for (study, site), group in sorted(groups.items()):
        metrics = [image_metrics(g.pixels) for g in group]
        passed = sum(1 for m in metrics if not qc_failures(m))
        rows.append({
            "study_id": study,
            "site_id": site,
            "images": len(group),
            "qc_pass_rate": round(passed / len(group), 4),
            "mean_brightness": round(float(np.mean([m["mean_brightness"] for m in metrics])), 4),
            "mean_sharpness": round(float(np.mean([m["sharpness"] for m in metrics])), 6),
            "mean_quality_score": round(float(np.mean([quality_score(m) for m in metrics])), 4),
        })
    return rows


def rows_to_csv(rows: list[dict[str, object]]) -> str:
    """Serialize KPI rows to CSV text for a BI tool such as Tableau."""
    if not rows:
        return ""
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()


def mean_difference_z(a: list[float], b: list[float]) -> float:
    """Two-sample z statistic for a mean difference (pooled standard error)."""
    if len(a) < 2 or len(b) < 2:
        raise ValueError("need at least two values per group")
    va, vb = float(np.var(a, ddof=1)), float(np.var(b, ddof=1))
    se = math.sqrt(va / len(a) + vb / len(b))
    if se == 0:
        return 0.0
    return (float(np.mean(a)) - float(np.mean(b))) / se
