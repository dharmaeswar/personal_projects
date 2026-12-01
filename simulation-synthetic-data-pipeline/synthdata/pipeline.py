"""One-call pipeline: sample scenes, render frames, gate, export."""

from __future__ import annotations

from .export import DATASET_VERSION, export_dataset
from .render import render
from .scene import SceneConfig, SceneSampler
from .validate import gate_dataset


def run_pipeline(
    n_frames: int = 50,
    seed: int = 42,
    config: SceneConfig | None = None,
    out_dir: str | None = None,
    reference_share: dict | None = None,
) -> dict:
    """Generate ``n_frames`` synthetic frames and gate them.

    Returns ``{"frames", "gate", "manifest", "out_dir"}``. When
    ``out_dir`` is given, frames and manifest are written there.
    Raises ``ValueError`` for a non-positive frame count.
    """
    if n_frames <= 0:
        raise ValueError("n_frames must be positive")
    cfg = config or SceneConfig()
    cfg.validate()
    sampler = SceneSampler(cfg, seed)
    frames = [render(sampler.sample(i)) for i in range(n_frames)]
    gate = gate_dataset(frames, cfg.width, cfg.height, reference_share)
    manifest = None
    if out_dir:
        manifest = export_dataset(frames, out_dir, seed, cfg)
    return {
        "frames": frames,
        "gate": gate,
        "manifest": manifest,
        "out_dir": out_dir,
        "dataset_version": DATASET_VERSION,
    }
