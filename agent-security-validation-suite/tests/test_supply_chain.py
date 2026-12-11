from agent_security.supply_chain import (
    Dependency, artifact_hash, demo_manifest, scan_dependencies,
)


def test_clean_dependency_passes():
    data = b"clean-bytes"
    dep = Dependency("requestsx", "2.31.0",
                     declared_hash=artifact_hash(data), artifact_bytes=data)
    report = scan_dependencies([dep])
    assert report.passed and report.findings == [] and report.risk_score == 0


def test_known_vulnerability_flagged_critical():
    report = scan_dependencies([Dependency("loglib", "2.14.1")])
    assert not report.passed
    assert report.by_severity("critical")[0].kind == "known-vulnerability"


def test_patched_version_not_flagged():
    report = scan_dependencies([Dependency("loglib", "2.17.0")])
    assert report.passed and report.findings == []


def test_hash_mismatch_quarantined():
    dep = Dependency("requestsx", "2.31.0", declared_hash="0" * 64,
                     artifact_bytes=b"tampered")
    report = scan_dependencies([dep])
    assert report.by_severity("critical")[0].kind == "hash-mismatch"


def test_unsigned_and_untrusted_source_flagged():
    dep = Dependency("httputil", "1.0.0", source="git-url", signed=False)
    kinds = {f.kind for f in scan_dependencies([dep]).findings}
    assert kinds == {"unsigned", "untrusted-source"}


def test_unpinned_and_license_are_lower_severity():
    dep = Dependency("copyleft-lib", "3.0.0", pinned=False, license="GPL-3.0")
    report = scan_dependencies([dep])
    assert report.passed  # medium/low only: reported, not blocking
    assert {f.kind for f in report.findings} == {"unpinned", "license"}


def test_duplicate_manifest_entry_flagged():
    deps = [Dependency("requestsx", "2.31.0"), Dependency("requestsx", "2.32.0")]
    assert scan_dependencies(deps).findings[0].kind == "duplicate"


def test_demo_manifest_risk_score_and_remediation():
    report = scan_dependencies(demo_manifest())
    assert report.scanned == 5 and not report.passed
    assert report.risk_score == 100  # capped: 40+25+25+10+10+3 > 100
    assert all(f.remediation for f in report.findings)
