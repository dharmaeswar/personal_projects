from metadata_platform.catalog import MetadataInstance
from metadata_platform.search import DiscoveryIndex


def _index():
    idx = DiscoveryIndex()
    idx.index_instance(MetadataInstance(
        "file_msa_acme", "Contract", 1,
        {"counterparty": "Acme Corp", "status": "approved", "amount": 120000},
        1, 1), owner="legal")
    idx.index_instance(MetadataInstance(
        "file_invoice_1042", "Invoice", 1,
        {"vendor": "Acme Corp", "amount": 42000, "paid": False},
        1, 2), owner="finance")
    idx.index_instance(MetadataInstance(
        "file_invoice_1043", "Invoice", 1,
        {"vendor": "Globex", "amount": 8500, "paid": True},
        1, 3), owner="finance")
    return idx


def test_full_text_search_matches_value_tokens():
    idx = _index()
    results = idx.search("acme")
    assert [r["object_id"] for r in results] == [
        "file_invoice_1042", "file_msa_acme"]


def test_search_is_token_and():
    idx = _index()
    assert [r["object_id"] for r in idx.search("acme globex")] == []


def test_search_case_insensitive():
    idx = _index()
    assert len(idx.search("ACME")) == 2


def test_template_facet():
    idx = _index()
    results = idx.search("", template="Invoice")
    assert [r["object_id"] for r in results] == [
        "file_invoice_1042", "file_invoice_1043"]


def test_owner_facet():
    idx = _index()
    results = idx.search("", owner="legal")
    assert [r["object_id"] for r in results] == ["file_msa_acme"]


def test_field_value_filter():
    idx = _index()
    results = idx.search("", template="Invoice", field="paid", value=False)
    assert [r["object_id"] for r in results] == ["file_invoice_1042"]


def test_pagination_is_stable():
    idx = _index()
    page1 = idx.search("", template="Invoice", limit=1, offset=0)
    page2 = idx.search("", template="Invoice", limit=1, offset=1)
    assert [r["object_id"] for r in page1] == ["file_invoice_1042"]
    assert [r["object_id"] for r in page2] == ["file_invoice_1043"]


def test_empty_query_returns_all():
    idx = _index()
    assert idx.count() == 3
    assert len(idx.search("")) == 3
