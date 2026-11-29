from cost_optimizer.chargeback import allocate, validate_tags


def row(team="seam", cost=100.0, tags=None):
    return {"service": "audience-api", "date": "2026-11-10", "resource_id": "api-1",
            "team": team, "cost_usd": cost,
            "tags": tags if tags is not None else
            {"team": team, "cost-center": "cc-4100", "environment": "prod"}}


def test_fully_tagged_row_has_no_missing_tags():
    assert validate_tags({"team": "seam", "cost-center": "cc-4100",
                          "environment": "prod"}) == []


def test_missing_tags_listed():
    assert validate_tags({"team": "seam"}) == ["cost-center", "environment"]


def test_allocate_splits_by_team_and_reports_untagged():
    rows = [row("seam", 100.0), row("platform", 50.0),
            row("seam", 25.0, tags={"team": "seam"})]
    report = allocate(rows)
    assert report["by_team"] == {"platform": 50.0, "seam": 100.0}
    assert report["untagged_usd"] == 25.0
    assert report["untagged_rows"] == 1
    assert report["total_usd"] == 175.0
    assert report["untagged_share"] == round(25.0 / 175.0, 4)
    assert report["untagged_detail"][0]["missing_tags"] == ["cost-center", "environment"]


def test_allocate_empty_input():
    report = allocate([])
    assert report["total_usd"] == 0.0 and report["untagged_share"] == 0.0
