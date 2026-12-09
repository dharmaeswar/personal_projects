"""Tests for the supply-chain security module (signed artifacts,
provenance records, manifest verification, deploy gate)."""

from ops.supply_chain import (
    Artifact,
    Provenance,
    build_manifest,
    gate_artifact,
    sha256_hex,
    verify_manifest,
)

KEY = b"demo-signing-key"
OTHER_KEY = b"someone-elses-key"


def _provenance():
    return Provenance(
        builder="gitlab-ci/platform-ops",
        source_repo="dharmaeswar/personal_projects",
        source_commit="abc1234",
        build_steps=["test", "build", "scan"],
        materials=["service/app.py", "docker/Dockerfile"],
    )


def _artifact(name="platform-ops:1.2.0", content=b"fake-image-bytes"):
    return Artifact.from_content(name, content, provenance=_provenance())


def test_sign_and_verify_round_trip():
    artifact = _artifact().sign(KEY)
    assert artifact.verify_signature(KEY) is True
    assert artifact.verify_signature(OTHER_KEY) is False


def test_unsigned_artifact_has_no_valid_signature():
    assert _artifact().verify_signature(KEY) is False


def test_tampered_digest_fails_signature():
    artifact = _artifact().sign(KEY)
    artifact.digest = sha256_hex(b"different-bytes")
    assert artifact.verify_signature(KEY) is False


def test_content_match_detects_tampering():
    artifact = _artifact(content=b"original-bytes")
    assert artifact.matches_content(b"original-bytes") is True
    assert artifact.matches_content(b"tampered-bytes") is False


def test_gate_allows_a_signed_provenanced_artifact():
    content = b"fake-image-bytes"
    artifact = _artifact(content=content).sign(KEY)
    allowed, reasons = gate_artifact(artifact, content, KEY)
    assert allowed is True and reasons == []


def test_gate_blocks_unsigned_artifact():
    content = b"fake-image-bytes"
    allowed, reasons = gate_artifact(_artifact(content=content), content, KEY)
    assert allowed is False
    assert any("unsigned" in r for r in reasons)


def test_gate_blocks_bad_signature():
    content = b"fake-image-bytes"
    artifact = _artifact(content=content).sign(OTHER_KEY)
    allowed, reasons = gate_artifact(artifact, content, KEY)
    assert allowed is False
    assert any("bad signature" in r for r in reasons)


def test_gate_blocks_tampered_content():
    artifact = _artifact(content=b"original-bytes").sign(KEY)
    allowed, reasons = gate_artifact(artifact, b"tampered-bytes", KEY)
    assert allowed is False
    assert any("digest mismatch" in r for r in reasons)


def test_gate_blocks_missing_provenance():
    content = b"fake-image-bytes"
    artifact = Artifact.from_content("platform-ops:1.2.0", content).sign(KEY)
    allowed, reasons = gate_artifact(artifact, content, KEY)
    assert allowed is False
    assert any("no provenance" in r for r in reasons)


def test_gate_blocks_incomplete_provenance():
    content = b"fake-image-bytes"
    thin = Provenance(builder="", source_repo="x", source_commit="y")
    artifact = Artifact.from_content("platform-ops:1.2.0", content,
                                     provenance=thin).sign(KEY)
    allowed, reasons = gate_artifact(artifact, content, KEY)
    assert allowed is False
    assert any("incomplete provenance" in r for r in reasons)


def test_manifest_verifies_intact_release():
    contents = {"a:1": b"alpha", "b:1": b"beta"}
    artifacts = [Artifact.from_content(n, c, _provenance()).sign(KEY)
                 for n, c in contents.items()]
    manifest = build_manifest(artifacts)
    assert verify_manifest(manifest, contents) == []


def test_manifest_catches_swapped_content():
    contents = {"a:1": b"alpha", "b:1": b"beta"}
    artifacts = [Artifact.from_content(n, c, _provenance()).sign(KEY)
                 for n, c in contents.items()]
    manifest = build_manifest(artifacts)
    problems = verify_manifest(manifest, {"a:1": b"alpha", "b:1": b"EVIL!"})
    assert problems == ["b:1: digest mismatch", "b:1: size mismatch"]


def test_manifest_catches_missing_content_and_tampered_digest():
    contents = {"a:1": b"alpha"}
    artifacts = [Artifact.from_content("a:1", b"alpha", _provenance()).sign(KEY)]
    manifest = build_manifest(artifacts)
    assert verify_manifest(manifest, {}) == ["a:1: content missing"]
    manifest["manifest_digest"] = "0" * 64
    assert "manifest: manifest digest mismatch" in verify_manifest(manifest, contents)


def test_manifest_rejects_duplicate_names():
    artifacts = [_artifact(name="dup:1"), _artifact(name="dup:1")]
    try:
        build_manifest(artifacts)
    except ValueError as exc:
        assert "duplicate artifact names" in str(exc)
    else:
        raise AssertionError("expected ValueError for duplicate names")
