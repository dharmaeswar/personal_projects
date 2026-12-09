import hashlib

from tool_test_automation import install_kit

FILES = {
    "tool.py": b"print('tool')\n",
    "config.yaml": b"temp: 200\n",
}


def test_manifest_records_sha256_and_size():
    manifest = install_kit.build_manifest(FILES)
    entry = next(e for e in manifest["files"]
                 if e["path"] == "tool.py")
    assert entry["sha256"] == hashlib.sha256(
        b"print('tool')\n").hexdigest()
    assert entry["size"] == 14
    assert manifest["version"] == install_kit.KIT_VERSION


def test_manifest_is_sorted_by_path():
    manifest = install_kit.build_manifest(FILES)
    paths = [e["path"] for e in manifest["files"]]
    assert paths == sorted(paths)


def test_install_script_verifies_before_copying():
    manifest = install_kit.build_manifest(FILES)
    script = install_kit.render_install_script(manifest)
    assert "sha256sum -c -" in script
    assert script.index("sha256sum -c -") < script.index('cp "tool.py"')
    assert "Installed 2 files" in script


def test_clean_kit_verifies():
    manifest = install_kit.build_manifest(FILES)
    assert install_kit.verify_kit(manifest, FILES) == []


def test_missing_file_is_reported():
    manifest = install_kit.build_manifest(FILES)
    problems = install_kit.verify_kit(manifest, {"tool.py": FILES["tool.py"]})
    assert problems == ["missing file: config.yaml"]


def test_corrupted_file_is_reported():
    manifest = install_kit.build_manifest(FILES)
    changed = dict(FILES)
    changed["tool.py"] = b"print('tampered')\n"
    problems = install_kit.verify_kit(manifest, changed)
    assert any("checksum mismatch: tool.py" in p for p in problems)
    assert any("size mismatch: tool.py" in p for p in problems)


def test_unexpected_file_is_reported():
    manifest = install_kit.build_manifest(FILES)
    extra = dict(FILES)
    extra["stowaway.txt"] = b"hi"
    problems = install_kit.verify_kit(manifest, extra)
    assert problems == ["unexpected file: stowaway.txt"]
