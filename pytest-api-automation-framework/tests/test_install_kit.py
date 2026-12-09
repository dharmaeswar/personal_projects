"""Tests for the qaops install-kit verification helpers.

Kits are built in tmp_path so every check runs against real files on
disk: a manifest built from a kit verifies clean, and each failure
mode (missing file, tampered file, bad version, extra file, missing
directory, malformed manifest) is reported as a violation, never an
exception.
"""
import json

from qaops.install_kit import build_manifest, check_kit, verify_kit


def _kit(tmp_path):
    """A small kit: a launcher script, a library file, a config."""
    (tmp_path / "bin").mkdir()
    (tmp_path / "lib").mkdir()
    (tmp_path / "bin" / "app").write_text("#!/bin/sh\necho hello\n")
    (tmp_path / "lib" / "util.py").write_text("def add(a, b):\n    return a + b\n")
    (tmp_path / "config.ini").write_text("[app]\nversion=1.2.3\n")
    return build_manifest(str(tmp_path), "1.2.3")


def test_valid_kit_verifies_clean(tmp_path):
    manifest = _kit(tmp_path)
    assert verify_kit(str(tmp_path), manifest) == []
    assert check_kit(str(tmp_path), manifest) is True


def test_manifest_round_trips_through_json(tmp_path):
    manifest = _kit(tmp_path)
    reloaded = json.loads(json.dumps(manifest))
    assert verify_kit(str(tmp_path), reloaded) == []
    assert reloaded["version"] == "1.2.3"
    assert len(reloaded["files"]) == 3


def test_tampered_file_fails_checksum(tmp_path):
    manifest = _kit(tmp_path)
    (tmp_path / "lib" / "util.py").write_text("def add(a, b):\n    return a - b\n")
    violations = verify_kit(str(tmp_path), manifest)
    assert len(violations) == 1
    assert "checksum mismatch: lib/util.py" in violations[0]
    assert check_kit(str(tmp_path), manifest) is False


def test_missing_file_reported(tmp_path):
    manifest = _kit(tmp_path)
    (tmp_path / "config.ini").unlink()
    violations = verify_kit(str(tmp_path), manifest)
    assert violations == ["missing file: config.ini"]


def test_bad_version_reported(tmp_path):
    manifest = _kit(tmp_path)
    manifest["version"] = "1.2"
    violations = verify_kit(str(tmp_path), manifest)
    assert any("version missing or not X.Y.Z" in v for v in violations)


def test_missing_version_reported(tmp_path):
    manifest = _kit(tmp_path)
    del manifest["version"]
    violations = verify_kit(str(tmp_path), manifest)
    assert any("version missing or not X.Y.Z" in v for v in violations)


def test_extra_file_reported_unless_allowed(tmp_path):
    manifest = _kit(tmp_path)
    (tmp_path / "stray.log").write_text("leftover\n")
    violations = verify_kit(str(tmp_path), manifest)
    assert violations == ["unexpected file in kit: stray.log"]
    assert verify_kit(str(tmp_path), manifest, allow_extra=True) == []


def test_missing_kit_directory_reported(tmp_path):
    manifest = _kit(tmp_path)
    missing = str(tmp_path / "no-such-kit")
    assert verify_kit(missing, manifest) == [
        f"kit directory missing: {missing!r}"]


def test_malformed_manifest_reported(tmp_path):
    manifest = _kit(tmp_path)
    assert verify_kit(str(tmp_path), ["not", "a", "dict"]) == [
        "manifest must be a JSON object"]
    assert verify_kit(str(tmp_path), {"version": "1.2.3"}) == [
        "manifest 'files' must be a list"]


def test_duplicate_manifest_entry_reported(tmp_path):
    manifest = _kit(tmp_path)
    manifest["files"].append(manifest["files"][0])
    violations = verify_kit(str(tmp_path), manifest)
    assert any("duplicate manifest entry" in v for v in violations)
