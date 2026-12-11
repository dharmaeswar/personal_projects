"""Demo: sensor release-quality dashboard summary on synthetic data."""
import json

from fleet.sensor_quality import ReleaseSignals, RepoHealth, SensorQualityStore

store = SensorQualityStore()
store.ingest_release(ReleaseSignals(
    version="7.23.0", platform="windows", endpoints=2_400_000,
    crash_rate=0.0003, install_failure_rate=0.003, cpu_p95_pct=4.2,
    memory_p95_mb=185.0, detection_latency_p95_s=13.0,
    heartbeat_gap_rate=0.0012))
store.ingest_release(ReleaseSignals(
    version="7.24.0", platform="windows", endpoints=1_800_000,
    crash_rate=0.0016, install_failure_rate=0.004, cpu_p95_pct=5.1,
    memory_p95_mb=210.0, detection_latency_p95_s=11.0,
    heartbeat_gap_rate=0.0010))
store.ingest_release(ReleaseSignals(
    version="7.24.0", platform="linux", endpoints=650_000,
    crash_rate=0.0002, install_failure_rate=0.002, cpu_p95_pct=3.4,
    memory_p95_mb=160.0, detection_latency_p95_s=9.0,
    heartbeat_gap_rate=0.0008))
for repo in [
    RepoHealth("sensor-core", 42, 6, 0.03, 0.02, 4),
    RepoHealth("sensor-ui", 31, 19, 0.22, 0.11, 23),
    RepoHealth("sensor-build", 18, 9, 0.14, 0.06, 12),
]:
    store.ingest_repo(repo)

report = {
    "dashboard": store.dashboard(),
    "windows_7_24_vs_7_23": store.compare("7.24.0", "windows", "7.23.0"),
}
print(json.dumps(report, indent=2))
with open("sensor_quality_report.json", "w") as fh:
    json.dump(report, fh, indent=2)
