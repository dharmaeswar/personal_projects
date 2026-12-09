from qe_triage.embeddings import DIM, cosine, embed, tokenize


def test_tokenize_lowercases_and_splits():
    assert tokenize("NullPointerException in Checkout-Pricing!") == [
        "nullpointerexception",
        "in",
        "checkout",
        "pricing",
    ]
    assert tokenize("") == []
    assert tokenize(None) == []


def test_embed_is_deterministic_and_normalized():
    a = embed("connection pool timeout in parallel suite")
    b = embed("connection pool timeout in parallel suite")
    assert a == b
    assert len(a) == DIM
    assert abs(sum(v * v for v in a) - 1.0) < 1e-9


def test_embed_empty_text_is_zero_vector():
    assert embed("") == [0.0] * DIM
    assert embed("   ") == [0.0] * DIM


def test_similar_texts_score_higher_than_unrelated():
    base = embed("connection pool timeout parallel tests")
    similar = embed("connection pool timeout parallel suite run")
    unrelated = embed("timezone date assertion midnight utc")
    assert cosine(base, similar) > cosine(base, unrelated)
    assert cosine(base, unrelated) < 0.5


def test_cosine_identical_is_one_and_zero_vector_is_zero():
    v = embed("flaky payment retry sandbox gateway")
    assert abs(cosine(v, v) - 1.0) < 1e-9
    assert cosine(v, [0.0] * DIM) == 0.0


def test_cosine_rejects_mismatched_lengths():
    try:
        cosine([1.0, 0.0], [1.0])
    except ValueError:
        return
    raise AssertionError("expected ValueError for mismatched lengths")
