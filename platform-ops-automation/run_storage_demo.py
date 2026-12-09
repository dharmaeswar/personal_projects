"""Demo runner: SAN storage capacity plan, benchmarks, backup/DR checks.

Usage: python run_storage_demo.py
Prints the storage platform report for the synthetic demo pools.
"""

from datetime import date

from ops.storage_platform import demo_backup_plan, demo_pools, storage_report

if __name__ == "__main__":
    print(storage_report(demo_pools(), demo_backup_plan(), date(2026, 12, 9)))
