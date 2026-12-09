"""Installation-kit verification for a built software package (stdlib only).

An installation kit is a directory plus a JSON manifest listing the
version and every file the kit must contain, with its SHA-256 checksum:

    {"version": "1.2.3",
     "files": [{"path": "bin/app", "sha256": "<hex>"},
               {"path": "lib/util.py", "sha256": "<hex>"}]}

``verify_kit(kit_dir, manifest)`` returns a list of violation strings;
an empty list means the kit is complete and intact. It never raises on
odd input — a missing directory, a malformed manifest, or an unreadable
file is reported as a violation, so a bad kit reads as a test failure,
not an error. ``build_manifest(kit_dir, version)`` walks a directory
and produces the manifest a kit would ship with.
"""
import hashlib
import os
import re

_VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")


def sha256_file(path):
    """Hex SHA-256 digest of the file at ``path``."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_manifest(kit_dir, version, exclude=("manifest.json",)):
    """Build a manifest dict for the files under ``kit_dir``.

    Paths are stored relative to ``kit_dir`` with forward slashes, in
    sorted order, so the same kit always produces the same manifest.
    Files named in ``exclude`` are skipped (the manifest itself is
    never part of its own checksum list).
    """
    entries = []
    for root, dirs, files in os.walk(kit_dir):
        dirs.sort()
        for name in sorted(files):
            full = os.path.join(root, name)
            rel = os.path.relpath(full, kit_dir).replace(os.sep, "/")
            if rel in exclude:
                continue
            entries.append({"path": rel, "sha256": sha256_file(full)})
    return {"version": version, "files": entries}


def verify_kit(kit_dir, manifest, allow_extra=False):
    """Verify an installation kit against its manifest.

    Checks, in order: the kit directory exists; the manifest has a
    version in ``X.Y.Z`` form; every listed file exists under the kit
    directory; every listed checksum matches the file on disk; and,
    unless ``allow_extra`` is true, no unexpected files are present.
    Returns a list of violation strings (empty means the kit is valid).
    """
    violations = []
    if not isinstance(kit_dir, str) or not os.path.isdir(kit_dir):
        return [f"kit directory missing: {kit_dir!r}"]
    if not isinstance(manifest, dict):
        return ["manifest must be a JSON object"]
    version = manifest.get("version")
    if not isinstance(version, str) or not _VERSION_RE.match(version):
        violations.append(
            f"version missing or not X.Y.Z: {version!r}")
    listed = manifest.get("files")
    if not isinstance(listed, list):
        violations.append("manifest 'files' must be a list")
        return violations
    seen = set()
    for entry in listed:
        if not isinstance(entry, dict):
            violations.append(f"manifest entry is not an object: {entry!r}")
            continue
        rel = entry.get("path")
        expected = entry.get("sha256")
        if not isinstance(rel, str) or not rel:
            violations.append(f"manifest entry has no path: {entry!r}")
            continue
        if rel in seen:
            violations.append(f"duplicate manifest entry: {rel}")
            continue
        seen.add(rel)
        full = os.path.join(kit_dir, *rel.split("/"))
        if not os.path.isfile(full):
            violations.append(f"missing file: {rel}")
            continue
        if not isinstance(expected, str):
            violations.append(f"no checksum for: {rel}")
            continue
        try:
            actual = sha256_file(full)
        except OSError as exc:
            violations.append(f"unreadable file: {rel} ({exc})")
            continue
        if actual != expected:
            violations.append(
                f"checksum mismatch: {rel} (expected {expected[:12]}..., "
                f"got {actual[:12]}...)")
    if not allow_extra:
        on_disk = set()
        for root, dirs, files in os.walk(kit_dir):
            dirs.sort()
            for name in sorted(files):
                full = os.path.join(root, name)
                on_disk.add(os.path.relpath(full, kit_dir)
                            .replace(os.sep, "/"))
        for extra in sorted(on_disk - seen):
            violations.append(f"unexpected file in kit: {extra}")
    return violations


def check_kit(kit_dir, manifest, allow_extra=False):
    """True when the kit satisfies its manifest (no violations)."""
    return verify_kit(kit_dir, manifest, allow_extra=allow_extra) == []
