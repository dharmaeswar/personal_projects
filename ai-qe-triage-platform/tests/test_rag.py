from qe_triage.rag import RagPipeline
from qe_triage.recommender import extract_fix, recommend


def test_extract_fix_pulls_fix_sentence():
    body = "Root cause: x. Fix: add a null guard and fall back to the database price. Test: y."
    assert extract_fix(body) == "add a null guard and fall back to the database price"
    assert extract_fix("No fix sentence here.") is None
    assert extract_fix("") is None


def test_triage_retrieves_the_matching_known_fix():
    pipeline = RagPipeline()
    result = {
        "test": "test_checkout_price_empty_cache",
        "suite": "checkout",
        "status": "fail",
        "error": "NullPointerException in checkout pricing after cache miss",
    }
    note = pipeline.triage(result)
    assert note["category"] == "assertion" or note["category"] == "unknown"
    assert "KF-001" in note["retrieved_doc_ids"]
    assert note["recommendations"]
    assert note["recommendations"][0]["doc_id"] == "KF-001"
    assert "null guard" in note["recommendations"][0]["fix"]
    assert "KF-001" in note["summary"]


def test_triage_passing_result_has_no_note():
    pipeline = RagPipeline()
    note = pipeline.triage({"test": "t1", "status": "pass"})
    assert note["status"] == "pass"
    assert note["triage"] is None


def test_triage_unmatched_failure_says_so_plainly():
    pipeline = RagPipeline()
    note = pipeline.triage(
        {
            "test": "test_zebra_quantum",
            "suite": "s",
            "status": "fail",
            "error": "Zebra quantum giraffe segmentation fault",
        }
    )
    assert note["category"] == "unknown"
    assert note["recommendations"] == []
    assert "No known fix matches" in note["summary"]


def test_triage_marks_flaky_from_history():
    from qe_triage.corpus import flatten_history

    pipeline = RagPipeline()
    note = pipeline.triage(
        {
            "test": "test_payment_retry_sandbox",
            "suite": "payments",
            "status": "fail",
            "error": "Timeout waiting for sandbox gateway response",
        },
        history=flatten_history(),
    )
    assert note["category"] == "flaky"
    assert "KF-002" in note["retrieved_doc_ids"]


def test_build_prompt_contains_failure_and_retrieved_docs():
    pipeline = RagPipeline()
    result = {
        "test": "test_search_startup_ci",
        "suite": "search",
        "status": "fail",
        "error": "Missing environment variable SEARCH_API_KEY",
    }
    retrieved = pipeline.store.search("missing environment variable search api key")
    prompt = pipeline.build_prompt(result, retrieved)
    assert "SEARCH_API_KEY" in prompt
    assert "KF-006" in prompt
    assert "Use ONLY the retrieved" in prompt


def test_recommend_skips_docs_without_a_fix_sentence():
    recs = recommend([("X", 0.9, {"title": "t", "body": "No fix here."})])
    assert recs == []


def test_triage_run_covers_all_failures():
    pipeline = RagPipeline()
    results = [
        {"test": "t1", "suite": "s", "status": "fail", "error": "Timeout waiting for gateway"},
        {"test": "t2", "suite": "s", "status": "pass"},
    ]
    notes = pipeline.triage_run(results)
    assert len(notes) == 2
    assert notes[0]["status"] == "fail"
    assert notes[1]["status"] == "pass"
