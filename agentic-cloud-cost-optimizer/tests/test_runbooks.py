from cost_optimizer.runbooks import RUNBOOKS, retrieve


def test_retrieve_finds_rightsizing_for_underutilised_query():
    results = retrieve("underutilised cpu memory instance is oversized")
    assert results and results[0]["id"] == "rb-rightsize"


def test_retrieve_finds_tagging_for_chargeback_query():
    results = retrieve("untagged spend chargeback allocation")
    assert results and results[0]["id"] == "rb-tagging"


def test_retrieve_returns_at_most_top_n():
    assert len(retrieve("cost", top_n=2)) == 2


def test_retrieve_empty_query_returns_nothing():
    assert retrieve("") == []


def test_every_runbook_has_id_title_and_text():
    for book in RUNBOOKS:
        assert book["id"] and book["title"] and book["text"]
