import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from governance.reporting_governance import (  # noqa: E402
    GovernanceRepository, ReportingAsset, run_reporting_governance, seed_assets,
)


def repo():
    r = GovernanceRepository()
    r.load(seed_assets(), on="2026-12-10")
    return r


def test_seed_inventory_merges_without_duplicates():
    r = repo()
    assert r.load(seed_assets(), on="2026-12-10") == 10


def test_dashboard_counts():
    d = repo().dashboard("2026-12-10")
    assert d["total_assets"] == 10 and d["active_assets"] == 7
    assert d["by_platform"] == {"Excel": 2, "Power BI": 2, "Snowflake": 3, "Tableau": 3}
    assert d["unowned_active"] == ["A003", "A009"]


def test_certify_requires_owner_and_steward():
    with pytest.raises(ValueError):
        repo().certify("A003", "2026-12-10")


def test_certify_retired_barred():
    with pytest.raises(ValueError):
        repo().certify("A008", "2026-12-10")


def test_assign_owner_then_certify():
    r = repo()
    r.assign_owner("A003", "di-stars", "a.steward", "2026-12-10")
    r.certify("A003", "2026-12-10")
    assert "A003" not in r.dashboard("2026-12-10")["uncertified_active"]


def test_stale_certification_expires():
    r = repo()
    assert r.expire_stale_certifications("2026-12-10") == ["A010"]


def test_stale_active_assets_flagged():
    assert repo().dashboard("2026-12-10")["stale_active"] == ["A010"]


def test_invalid_asset_rejected():
    with pytest.raises(ValueError):
        ReportingAsset("X", "x", "Looker").validate()


def test_end_to_end_report():
    report = run_reporting_governance()
    assert report["expired_this_run"] == ["A010"]
    assert report["unowned_active"] == []
    assert report["certified_active"] == 4  # A001, A002, A005, A009
    assert report["history_events"] > 10
