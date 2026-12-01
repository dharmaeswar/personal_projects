"""Dataset export: JSONL frames plus a versioned manifest.

Every export is reproducible from its manifest alone: dataset version,
seed, scene config, per-file SHA-256 checksums, and the frame count.
A consumer re-checks the checksums before training on the data, so a
corrupt or half-written export is caught instead of silently used.
"""

from __future__ import annotations

import hashlib
import json
import os

from .render import frame_from_jsonable, frame_to_jsonable

DATASET_VERSION = "synth-sim-v1"
FRAMES_FILE = "frames.jsonl"
MANIFEST_FILE = "manifest.json"


def _sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def export_dataset(frames: list, out_dir: str, seed: int, config) -> dict:
    """Write frames + manifest to ``out_dir``; returns the manifest dict."""
    os.makedirs(out_dir, exist_ok=True)
    frames_path = os.path.join(out_dir, FRAMES_FILE)
    with open(frames_path, "w", encoding="utf-8") as fh:
        for frame in frames:
            fh.write(json.dumps(frame_to_jsonable(frame)) + "\n")
    manifest = {
        "dataset_version": DATASET_VERSION,
        "seed": seed,
        "n_frames": len(frames),
        "width": config.width,
        "height": config.height,
        "files": {
            FRAMES_FILE: {
                "sha256": _sha256_file(frames_path),
                "n_frames": len(frames),
            }
        },
    }
    manifest_path = os.path.join(out_dir, MANIFEST_FILE)
    with open(manifest_path, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)
    return manifest


def load_manifest(out_dir: str) -> dict:
    with open(os.path.join(out_dir, MANIFEST_FILE), encoding="utf-8") as fh:
        return json.load(fh)


def verify_export(out_dir: str) -> list:
    """Re-check every checksum in the manifest; returns a list of problems."""
    manifest = load_manifest(out_dir)
    problems = []
    for name, info in manifest["files"].items():
        path = os.path.join(out_dir, name)
        if not os.path.exists(path):
            problems.append(f"missing file {name}")
            continue
        if _sha256_file(path) != info["sha256"]:
            problems.append(f"checksum mismatch for {name}")
    return problems


def load_frames(out_dir: str) -> list:
    """Load exported frames back (round-trip used by tests and consumers)."""
    frames = []
    with open(os.path.join(out_dir, FRAMES_FILE), encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                frames.append(frame_from_jsonable(json.loads(line)))
    return frames
