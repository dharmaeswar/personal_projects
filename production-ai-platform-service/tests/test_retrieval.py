from ai_platform.retrieval import RetrievalIndex, chunk_text, tokenize


def test_retrieve_prior_authorization_top_hit():
    index = RetrievalIndex()
    hits = index.retrieve("How does prior authorization work?")
    assert hits[0]["doc_id"] == "PA-001"
    assert hits[0]["score"] > 0


def test_retrieve_refill_reminder_top_hit():
    index = RetrievalIndex()
    hits = index.retrieve("When is a refill reminder sent?")
    assert hits[0]["doc_id"] == "RF-002"


def test_retrieve_drug_interaction_top_hit():
    index = RetrievalIndex()
    hits = index.retrieve("drug interaction check pharmacist review")
    assert hits[0]["doc_id"] == "DI-003"


def test_retrieve_unrelated_query_returns_nothing():
    index = RetrievalIndex()
    assert index.retrieve("quantum chromodynamics lattice gauge") == []


def test_retrieve_top_k_limit_respected():
    index = RetrievalIndex()
    hits = index.retrieve("drug", top_k=2)
    assert len(hits) <= 2


def test_retrieve_snippet_is_first_chunk():
    index = RetrievalIndex()
    hits = index.retrieve("mail order delivery five business days")
    assert hits[0]["doc_id"] == "MO-005"
    assert hits[0]["snippet"].startswith("Mail-order fulfillment")


def test_chunk_text_respects_max_chars():
    chunks = chunk_text("one two three four five six seven", max_chars=10)
    assert all(len(c) <= 10 for c in chunks)
    assert " ".join(chunks) == "one two three four five six seven"


def test_tokenize_lowercases_and_strips_punctuation():
    assert tokenize("Prior-Authorization, please!") == [
        "prior", "authorization", "please"]
