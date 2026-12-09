"""Versioned installation-kit builder and verifier.

A kit is a manifest: version, file list, and a SHA-256 checksum plus
size per file. The rendered Bash install script verifies every
checksum before copying anything, and ``verify_kit`` re-checks an
installed directory against its manifest, reporting missing files,
checksum mismatches and unexpected extras.
"""

import hashlib

KIT_VERSION = "1.0.0"


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def build_manifest(files, version=KIT_VERSION):
    """Build a manifest from {relative path: bytes}.

    Returns {"version": str, "files": [{"path", "sha256", "size"}]},
    sorted by path so the manifest is deterministic.
    """
    entries = []
    for path in sorted(files):
        data = files[path]
        entries.append({
            "path": path,
            "sha256": _sha256(data),
            "size": len(data),
        })
    return {"version": version, "files": entries}


def render_install_script(manifest, target_dir="/opt/tool-software"):
    """Render a Bash install script that verifies then installs."""
    lines = [
        "#!/bin/bash",
        "# Installation kit %s - verifies checksums, then installs."
        % manifest["version"],
        "set -euo pipefail",
        'TARGET_DIR="%s"' % target_dir,
        'mkdir -p "$TARGET_DIR"',
        "",
    ]
    for entry in manifest["files"]:
        lines.append(
            'echo "%s  %s" | sha256sum -c -'
            % (entry["sha256"], entry["path"]))
    lines.append("")
    for entry in manifest["files"]:
        lines.append('cp "%s" "$TARGET_DIR/"' % entry["path"])
    lines.append('echo "Installed %d files to $TARGET_DIR"'
                 % len(manifest["files"]))
    return "\n".join(lines) + "\n"


def verify_kit(manifest, files):
    """Verify {relative path: bytes} against a manifest.

    Returns a list of problem strings; empty means the kit is intact.
    """
    problems = []
    seen = set()
    for entry in manifest["files"]:
        path = entry["path"]
        seen.add(path)
        if path not in files:
            problems.append("missing file: %s" % path)
            continue
        data = files[path]
        if len(data) != entry["size"]:
            problems.append(
                "size mismatch: %s (%d bytes, expected %d)"
                % (path, len(data), entry["size"]))
        if _sha256(data) != entry["sha256"]:
            problems.append("checksum mismatch: %s" % path)
    for path in sorted(files):
        if path not in seen:
            problems.append("unexpected file: %s" % path)
    return problems
