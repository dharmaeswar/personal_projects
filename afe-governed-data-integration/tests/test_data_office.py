from afe_data.data_office import (
    DataProduct,
    Expectation,
    demo,
    ingest_api_pages,
    ingest_csv,
    ingest_tsv,
    partition_and_bucket,
    publish,
    segregate,
)

ROWS = [
    {"security_id": "SEC-1", "as_of_date": "2026-12-09", "price": "10.0"},
    {"security_id": "SEC-2", "as_of_date": "2026-12-10", "price": "20.0"},
]


def product(**kw):
    base = dict(name="prices", policy="public-internal",
                partition_key="as_of_date", bucket_key="security_id")
    base.update(kw)
    return DataProduct(**base)


def test_ingest_csv():
    rows = ingest_csv("a,b\n1,2\n3,4\n")
    assert rows == [{"a": "1", "b": "2"}, {"a": "3", "b": "4"}]


def test_ingest_tsv():
    assert ingest_tsv("a\tb\n1\t2\n") == [{"a": "1", "b": "2"}]


def test_ingest_api_pages_flattens():
    assert ingest_api_pages([[{"a": 1}], [{"a": 2}, {"a": 3}]]) == [
        {"a": 1}, {"a": 2}, {"a": 3}]


def test_expectation_not_null_counts_blanks():
    r = Expectation("price", "not_null").check(
        [{"price": "1"}, {"price": ""}, {}])
    assert r["failures"] == 2 and not r["passed"]


def test_expectation_unique_flags_duplicates():
    r = Expectation("security_id", "unique").check(ROWS + [ROWS[0]])
    assert r["failures"] == 1


def test_expectation_in_set():
    e = Expectation("asset_class", "in_set", values=("equity", "fx"))
    assert e.check([{"asset_class": "equity"}])["passed"]
    assert not e.check([{"asset_class": "crypto"}])["passed"]


def test_expectation_between_rejects_negative_and_text():
    e = Expectation("price", "between", low=0.0)
    assert e.check(ROWS)["passed"]
    assert e.check([{"price": "-1"}, {"price": "n/a"}])["failures"] == 2


def test_partition_and_bucket_groups_by_date():
    layout = partition_and_bucket(ROWS, product())
    assert set(layout) == {"2026-12-09", "2026-12-10"}
    assert sum(len(b) for bs in layout.values() for b in bs.values()) == 2


def test_bucket_is_deterministic():
    a = partition_and_bucket(ROWS, product())
    b = partition_and_bucket(ROWS, product())
    assert {p: sorted(bs) for p, bs in a.items()} == {
        p: sorted(bs) for p, bs in b.items()}


def test_publish_success_carries_lineage_and_sla():
    pub = publish(ROWS, product(
        expectations=[Expectation("security_id", "unique")]),
        "csv", sla_hours=24, age_hours=6)
    assert pub["published"] and pub["sla"]["met"]
    assert pub["lineage"]["source"] == "csv"
    assert pub["partitions"] == {"2026-12-09": 1, "2026-12-10": 1}


def test_publish_blocked_by_failed_expectation():
    pub = publish(ROWS + [ROWS[0]], product(
        expectations=[Expectation("security_id", "unique")]),
        "csv", sla_hours=24, age_hours=6)
    assert not pub["published"]


def test_publish_blocked_by_sla_breach():
    pub = publish(ROWS, product(), "csv", sla_hours=24, age_hours=30)
    assert not pub["published"] and not pub["sla"]["met"]


def test_segregate_keeps_restricted_separate():
    pubs = [
        publish(ROWS, product(), "csv", 24, 6),
        publish(ROWS, product(name="accounts", policy="restricted"),
                "tsv", 24, 6),
    ]
    out = segregate(pubs)
    assert out == {"public-internal": ["prices"],
                   "restricted": ["accounts"]}


def test_demo_publishes_both_products():
    result = demo()
    assert all(p["published"] for p in result["publications"])
    assert result["segregated"]["restricted"] == ["client-accounts"]
