import pytest

from db_platform.metadata import MetadataCatalog, Table


def _catalog():
    c = MetadataCatalog()
    c.register(Table("gold.daily_revenue", owner="dharma",
                     description="Daily revenue by region and category.",
                     tags=["finance", "gold"], upstream=["silver.orders"],
                     certified_metrics=["monthly_revenue"]))
    c.register(Table("silver.orders", owner="dharma",
                     description="Cleaned orders.", tags=["silver"],
                     upstream=["bronze.orders"]))
    c.register(Table("bronze.orders", owner="",
                     description="Raw orders.", tags=["bronze"]))
    c.register(Table("dim.customer", owner="dharma", description="Customer dimension.",
                     tags=["pii"], contains_pii=True, upstream=[]))
    return c


def test_len():
    assert len(_catalog()) == 4


def test_get_unknown_raises():
    with pytest.raises(KeyError):
        _catalog().get("nope")


def test_search_by_name():
    assert [t.name for t in _catalog().search("revenue")] == ["gold.daily_revenue"]


def test_search_by_tag():
    assert [t.name for t in _catalog().search("gold")] == ["gold.daily_revenue"]


def test_search_case_insensitive():
    assert len(_catalog().search("REVENUE")) == 1


def test_search_no_match():
    assert _catalog().search("zzz") == []


def test_by_tag():
    assert [t.name for t in _catalog().by_tag("bronze")] == ["bronze.orders"]


def test_pii_tables():
    assert [t.name for t in _catalog().pii_tables()] == ["dim.customer"]


def test_orphan_tables():
    assert [t.name for t in _catalog().orphan_tables()] == ["bronze.orders"]


def test_trust_score_full():
    assert _catalog().trust_score("gold.daily_revenue") == 100


def test_trust_score_partial():
    # silver.orders: description + owner + upstream, no certified metric
    assert _catalog().trust_score("silver.orders") == 75


def test_trust_score_low():
    # bronze.orders: description only
    assert _catalog().trust_score("bronze.orders") == 25


def test_lineage_upstream():
    assert _catalog().lineage("gold.daily_revenue") == ["silver.orders", "bronze.orders"]


def test_lineage_downstream():
    assert _catalog().lineage("bronze.orders", direction="downstream") == ["silver.orders", "gold.daily_revenue"]


def test_lineage_unknown_table_empty():
    assert _catalog().lineage("nope") == []


def test_check_flags_orphan():
    problems = _catalog().check()
    assert any("bronze.orders" in p and "no owner" in p for p in problems)
