"""Sensor release-quality metrics backend (added Dec 11, 2026).

Models the backend behind a sensor quality dashboard: ingest per-release
health signals from endpoint cohorts, score each release, compare it with
the previous release, rank repo-health signals so attention goes to the
highest-priority work first, and emit one dashboard summary dict (the
shape a REST API / dashboard frontend would consume).

All data is synthetic. No real sensor, endpoint agent, log platform or
dashboard is involved; storage is in-memory and the "API" is plain
Python functions returning JSON-ready dicts.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Signal thresholds: (warn, fail). Rates are fractions unless noted.
THRESHOLDS = {
    "crash_rate": (0.001, 0.005),          # sensor crashes / endpoint-days
    "install_failure_rate": (0.01, 0.03),  # failed installs / attempts
    "cpu_p95_pct": (8.0, 15.0),            # p95 sensor CPU, percent
    "memory_p95_mb": (250.0, 400.0),       # p95 sensor memory, MB
    "detection_latency_p95_s": (30.0, 60.0),
    "heartbeat_gap_rate": (0.005, 0.02),   # endpoints silent > 24h
}
SIGNAL_WEIGHTS = {
    "crash_rate": 3.0,
    "install_failure_rate": 2.0,
    "cpu_p95_pct": 1.0,
    "memory_p95_mb": 1.0,
    "detection_latency_p95_s": 2.0,
    "heartbeat_gap_rate": 2.0,
}


@dataclass
class ReleaseSignals:
    version: str
    platform: str
    endpoints: int
    crash_rate: float
    install_failure_rate: float
    cpu_p95_pct: float
    memory_p95_mb: float
    detection_latency_p95_s: float
    heartbeat_gap_rate: float

    def validate(self) -> None:
        if not self.version or not self.platform:
            raise ValueError("version and platform are required")
        if self.endpoints <= 0:
            raise ValueError("endpoints must be positive")
        for name in THRESHOLDS:
            value = getattr(self, name)
            if value is None or value < 0:
                raise ValueError(f"{name} must be a non-negative number")
        for rate in ("crash_rate", "install_failure_rate", "heartbeat_gap_rate"):
            if getattr(self, rate) > 1:
                raise ValueError(f"{rate} must be a fraction <= 1")


def signal_status(name: str, value: float) -> str:
    warn, fail = THRESHOLDS[name]
    if value >= fail:
        return "fail"
    if value >= warn:
        return "warn"
    return "pass"


def health_score(signals: ReleaseSignals) -> float:
    """Weighted 0-100 score: pass=100, warn=60, fail=0 per signal."""
    signals.validate()
    total = sum(SIGNAL_WEIGHTS.values())
    earned = 0.0
    for name, weight in SIGNAL_WEIGHTS.items():
        status = signal_status(name, getattr(signals, name))
        earned += weight * {"pass": 100.0, "warn": 60.0, "fail": 0.0}[status]
    return round(earned / total, 1)


def release_verdict(signals: ReleaseSignals) -> str:
    """healthy / watch / unhealthy from the worst signal + score."""
    statuses = [signal_status(n, getattr(signals, n)) for n in THRESHOLDS]
    if "fail" in statuses:
        return "unhealthy"
    if "warn" in statuses or health_score(signals) < 90:
        return "watch"
    return "healthy"


@dataclass
class RepoHealth:
    repo: str
    open_prs: int
    stale_prs: int          # open > 14 days without review
    ci_failure_rate: float  # fraction of main-branch runs failing
    flaky_test_rate: float  # fraction of tests flaky in last 7 days
    days_since_release: int

    def validate(self) -> None:
        if not self.repo:
            raise ValueError("repo is required")
        if min(self.open_prs, self.stale_prs, self.days_since_release) < 0:
            raise ValueError("counts must be non-negative")
        if self.stale_prs > self.open_prs:
            raise ValueError("stale_prs cannot exceed open_prs")
        for rate in (self.ci_failure_rate, self.flaky_test_rate):
            if not 0 <= rate <= 1:
                raise ValueError("rates must be fractions in [0, 1]")


def repo_risk_score(repo: RepoHealth) -> float:
    """0-100, higher = needs attention sooner. Deterministic weights."""
    repo.validate()
    stale_ratio = repo.stale_prs / repo.open_prs if repo.open_prs else 0.0
    score = (
        35 * stale_ratio
        + 30 * repo.ci_failure_rate
        + 20 * repo.flaky_test_rate
        + min(repo.days_since_release, 30) / 30 * 15
    )
    return round(min(score, 100.0), 1)


@dataclass
class SensorQualityStore:
    """In-memory store + dashboard summary (single source of truth)."""

    releases: list[ReleaseSignals] = field(default_factory=list)
    repos: list[RepoHealth] = field(default_factory=list)

    def ingest_release(self, signals: ReleaseSignals) -> dict:
        signals.validate()
        # Re-ingesting the same version+platform replaces, never duplicates.
        self.releases = [
            r for r in self.releases
            if not (r.version == signals.version and r.platform == signals.platform)
        ]
        self.releases.append(signals)
        return self.release_summary(signals.version, signals.platform)

    def ingest_repo(self, repo: RepoHealth) -> None:
        repo.validate()
        self.repos = [r for r in self.repos if r.repo != repo.repo]
        self.repos.append(repo)

    def release_summary(self, version: str, platform: str) -> dict:
        match = [r for r in self.releases
                 if r.version == version and r.platform == platform]
        if not match:
            raise KeyError(f"no release {version} for {platform}")
        r = match[0]
        return {
            "version": r.version,
            "platform": r.platform,
            "endpoints": r.endpoints,
            "health_score": health_score(r),
            "verdict": release_verdict(r),
            "signals": {
                name: {"value": getattr(r, name),
                       "status": signal_status(name, getattr(r, name))}
                for name in THRESHOLDS
            },
        }

    def compare(self, version: str, platform: str,
                previous_version: str) -> dict:
        """Delta vs previous release; regression = signal got worse."""
        cur = self.release_summary(version, platform)
        prev = self.release_summary(previous_version, platform)
        deltas, regressions = {}, []
        for name in THRESHOLDS:
            delta = round(cur["signals"][name]["value"]
                          - prev["signals"][name]["value"], 6)
            deltas[name] = delta
            if delta > 0 and cur["signals"][name]["status"] != "pass":
                regressions.append(name)
        return {
            "version": version,
            "previous_version": previous_version,
            "platform": platform,
            "score_delta": round(cur["health_score"] - prev["health_score"], 1),
            "signal_deltas": deltas,
            "regressions": regressions,
        }

    def attention_queue(self, limit: int = 5) -> list[dict]:
        """Repos ranked worst-first for the repo-health rotation."""
        ranked = sorted(self.repos, key=repo_risk_score, reverse=True)
        return [
            {"repo": r.repo, "risk_score": repo_risk_score(r),
             "stale_prs": r.stale_prs, "open_prs": r.open_prs,
             "ci_failure_rate": r.ci_failure_rate,
             "flaky_test_rate": r.flaky_test_rate,
             "days_since_release": r.days_since_release}
            for r in ranked[:limit]
        ]

    def dashboard(self) -> dict:
        """One trusted picture: release health + repo attention queue."""
        summaries = [self.release_summary(r.version, r.platform)
                     for r in self.releases]
        total_endpoints = sum(s["endpoints"] for s in summaries)
        weighted = (
            round(sum(s["health_score"] * s["endpoints"] for s in summaries)
                  / total_endpoints, 1) if total_endpoints else None
        )
        return {
            "releases": summaries,
            "total_endpoints": total_endpoints,
            "endpoint_weighted_health_score": weighted,
            "unhealthy_releases": [s["version"] for s in summaries
                                   if s["verdict"] == "unhealthy"],
            "attention_queue": self.attention_queue(),
        }
