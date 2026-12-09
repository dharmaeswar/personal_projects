"""Software supply-chain security for the platform's paved roads.

Added Dec 9, 2026, for a CrowdStrike — Experienced Platform Engineer
(R30811) application: the role embeds supply-chain security into the
platform's golden paths through build provenance, signed artifacts,
merge-request gates, protected branches, secret detection, and policy
enforcement. This module is the artifact-integrity half of that job:
every artifact the platform ships gets a SHA-256 digest, a provenance
record (builder, source commit, build steps, materials — the SLSA
shape), and a signature; the deploy gate refuses unsigned artifacts,
artifacts whose content no longer matches their digest, and artifacts
with missing provenance.

The cryptography is demonstration-grade: signatures are HMAC-SHA256
over (name, digest) with a shared key, standing in for a real signing
service (Sigstore/cosign in production). No real registry, signer, or
cluster is contacted, and all artifacts here are local byte strings.
"""

from __future__ import annotations

import hashlib
import hmac as hmac_mod
from dataclasses import dataclass, field


def sha256_hex(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


@dataclass
class Provenance:
    """Where an artifact came from — the SLSA-shaped build record."""

    builder: str  # e.g. "gitlab-ci/platform-ops"
    source_repo: str
    source_commit: str
    build_steps: list[str] = field(default_factory=list)
    materials: list[str] = field(default_factory=list)

    def is_complete(self) -> bool:
        return bool(self.builder and self.source_repo and self.source_commit)


@dataclass
class Artifact:
    """A shippable artifact: name, content digest, provenance, signature."""

    name: str
    digest: str  # sha256 hex of the content bytes
    size_bytes: int
    provenance: Provenance | None = None
    signature: str | None = None  # HMAC-SHA256 hex over name + digest

    @classmethod
    def from_content(cls, name: str, content: bytes,
                     provenance: Provenance | None = None) -> "Artifact":
        return cls(name=name, digest=sha256_hex(content),
                   size_bytes=len(content), provenance=provenance)

    def sign(self, key: bytes) -> "Artifact":
        message = f"{self.name}:{self.digest}".encode("utf-8")
        self.signature = hmac_mod.new(key, message, hashlib.sha256).hexdigest()
        return self

    def verify_signature(self, key: bytes) -> bool:
        if not self.signature:
            return False
        message = f"{self.name}:{self.digest}".encode("utf-8")
        expected = hmac_mod.new(key, message, hashlib.sha256).hexdigest()
        return hmac_mod.compare_digest(self.signature, expected)

    def matches_content(self, content: bytes) -> bool:
        return sha256_hex(content) == self.digest


def build_manifest(artifacts: list[Artifact]) -> dict:
    """A signed manifest for a release: one entry per artifact plus a
    manifest digest over the sorted entries, so a swapped entry is
    detectable without re-reading every artifact."""
    names = [a.name for a in artifacts]
    if len(set(names)) != len(names):
        raise ValueError("duplicate artifact names in manifest")
    entries = [
        {
            "name": a.name,
            "digest": a.digest,
            "size_bytes": a.size_bytes,
            "signature": a.signature,
            "builder": a.provenance.builder if a.provenance else None,
        }
        for a in sorted(artifacts, key=lambda a: a.name)
    ]
    manifest_digest = sha256_hex(
        "\n".join(f"{e['name']}:{e['digest']}" for e in entries).encode("utf-8"))
    return {"entries": entries, "manifest_digest": manifest_digest}


def verify_manifest(manifest: dict, contents: dict[str, bytes]) -> list[str]:
    """Check every manifest entry against the supplied content bytes.
    Returns the list of problems found (empty means the release is
    intact)."""
    problems: list[str] = []
    entries = manifest.get("entries", [])
    for entry in entries:
        name = entry["name"]
        if name not in contents:
            problems.append(f"{name}: content missing")
            continue
        if sha256_hex(contents[name]) != entry["digest"]:
            problems.append(f"{name}: digest mismatch")
        if entry.get("size_bytes") != len(contents[name]):
            problems.append(f"{name}: size mismatch")
    expected = sha256_hex(
        "\n".join(f"{e['name']}:{e['digest']}" for e in entries).encode("utf-8"))
    if expected != manifest.get("manifest_digest"):
        problems.append("manifest: manifest digest mismatch")
    return problems


def gate_artifact(artifact: Artifact, content: bytes, key: bytes) -> tuple[bool, list[str]]:
    """The deploy gate for one artifact. Returns (allowed, reasons).
    An artifact ships only when its content matches its digest, its
    signature verifies, and its provenance record is complete."""
    reasons: list[str] = []
    if not artifact.matches_content(content):
        reasons.append("digest mismatch: content does not match recorded digest")
    if not artifact.signature:
        reasons.append("unsigned: no signature present")
    elif not artifact.verify_signature(key):
        reasons.append("bad signature: signature does not verify with this key")
    if artifact.provenance is None:
        reasons.append("no provenance: build record missing")
    elif not artifact.provenance.is_complete():
        reasons.append("incomplete provenance: builder, repo, or commit missing")
    return (not reasons), reasons
