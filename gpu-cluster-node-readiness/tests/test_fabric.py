"""Tests for abstracted filesystem / interconnect checks (fabric)."""

from cluster_readiness import (
    FilesystemState,
    InterconnectState,
    check_filesystem,
    check_interconnect,
)


def test_healthy_filesystem_passes():
    result = check_filesystem(FilesystemState("scratch"))
    assert result.verdict == "pass"
    assert result.name == "filesystem:scratch"


def test_filesystem_mounts_down_fails():
    result = check_filesystem(FilesystemState("scratch", mounts_ok=False))
    assert result.verdict == "fail"
    assert "mounts are down" in result.detail


def test_filesystem_metadata_latency_fails():
    result = check_filesystem(
        FilesystemState("scratch", metadata_latency_ms=120.0)
    )
    assert result.verdict == "fail"
    assert "metadata latency" in result.detail


def test_filesystem_low_throughput_warns():
    result = check_filesystem(
        FilesystemState("scratch", throughput_gib_s=2.0)
    )
    assert result.verdict == "warn"
    assert "throughput low" in result.detail


def test_filesystem_capacity_warns():
    result = check_filesystem(
        FilesystemState("scratch", capacity_used_pct=95.0)
    )
    assert result.verdict == "warn"
    assert "capacity nearly full" in result.detail


def test_healthy_interconnect_passes():
    result = check_interconnect(InterconnectState("fabric-a"))
    assert result.verdict == "pass"


def test_interconnect_links_down_fails():
    result = check_interconnect(
        InterconnectState("fabric-a", links_up=28, links_total=32)
    )
    assert result.verdict == "fail"
    assert "links down" in result.detail


def test_interconnect_error_rate_fails():
    result = check_interconnect(
        InterconnectState("fabric-a", error_rate=0.01)
    )
    assert result.verdict == "fail"
    assert "error rate high" in result.detail


def test_interconnect_small_error_rate_warns():
    result = check_interconnect(
        InterconnectState("fabric-a", error_rate=0.0005)
    )
    assert result.verdict == "warn"
    assert "non-zero error rate" in result.detail
