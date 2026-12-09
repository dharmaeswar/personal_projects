"""Seeded synthetic corpus: known-fix knowledge base + CI run history.

All data is invented and fixed-seed. No real repository, test suite,
service, or failure is used. The known-fix documents are the retrieval
corpus for the RAG pipeline; the run history is what flakiness detection
reads. Real data would come from the CI system's test-report API.
"""

# Known-fix documents: id, title, body. The body is what gets embedded.
KNOWN_FIXES = [
    (
        "KF-001",
        "Null check after cache miss in checkout pricing",
        "NullPointerException in checkout pricing after a cache miss. "
        "Root cause: the price lookup returns None on a cold cache and the "
        "caller dereferences it without a guard. Fix: add a null guard and "
        "fall back to the database price, then warm the cache. "
        "Test: checkout pricing with an empty cache.",
    ),
    (
        "KF-002",
        "Flaky payment retry caused by fixed sleep instead of backoff",
        "Payment retry test fails intermittently with a timeout. Root cause: "
        "the test sleeps a fixed 200ms and the sandbox gateway sometimes "
        "answers slower. Fix: replace the fixed sleep with exponential "
        "backoff and a 5 second deadline, and retry on timeout only. "
        "Test: payment retry against the sandbox gateway.",
    ),
    (
        "KF-003",
        "Database connection pool exhausted under parallel tests",
        "Connection refused and pool timeout errors when the suite runs in "
        "parallel. Root cause: each test class opens its own pool and the "
        "database caps connections at 20. Fix: share one pool per worker, "
        "cap parallelism at 4, and close connections in teardown. "
        "Test: parallel suite run with the connection pool.",
    ),
    (
        "KF-004",
        "Stale schema after migration not applied in test container",
        "Tests fail with column does not exist after a migration lands. "
        "Root cause: the test container image pins an old schema snapshot "
        "and the migration step is skipped on cache hit. Fix: rebuild the "
        "test image on migration change and run migrations before the suite. "
        "Test: migration applied then schema-dependent tests.",
    ),
    (
        "KF-005",
        "Timezone-dependent date assertion fails after midnight UTC",
        "Date assertion fails only on runs after midnight UTC. Root cause: "
        "the test builds the expected date from local time while the service "
        "uses UTC. Fix: construct both dates in UTC and freeze the clock in "
        "the test. Test: date boundary around midnight UTC.",
    ),
    (
        "KF-006",
        "Missing environment variable in CI for the search service",
        "Search service tests fail in CI with missing environment variable "
        "SEARCH_API_KEY. Root cause: the variable is set locally but never "
        "added to the CI secrets. Fix: add SEARCH_API_KEY to CI secrets and "
        "fail fast with a named error when it is absent. "
        "Test: search service startup in CI.",
    ),
    (
        "KF-007",
        "Dependency version drift breaks the PDF renderer",
        "PDF renderer tests fail after a minor version bump of the rendering "
        "library. Root cause: the library changed its default font metrics "
        "in a minor release and the lockfile was not pinned. Fix: pin the "
        "library version, regenerate golden files, and add a version guard. "
        "Test: PDF rendering golden-file comparison.",
    ),
    (
        "KF-008",
        "Race in the inventory reservation counter",
        "Inventory reservation test fails under load with a count mismatch. "
        "Root cause: two workers read-modify-write the same counter without "
        "a lock, so one update is lost. Fix: use an atomic increment or a "
        "row lock, and assert the final count after both workers finish. "
        "Test: concurrent inventory reservations.",
    ),
]

# Seeded CI runs: run_id -> list of test results. Each result is a dict
# with test, suite, status ("pass"/"fail"), duration_s, and (on failure)
# an error signature string. History is deliberately mixed so some tests
# are flaky (pass and fail across runs) and some fail consistently.
RUN_HISTORY = {
    "run-101": [
        {"test": "test_checkout_price_empty_cache", "suite": "checkout", "status": "fail", "duration_s": 1.2, "error": "NullPointerException in checkout pricing after cache miss"},
        {"test": "test_payment_retry_sandbox", "suite": "payments", "status": "fail", "duration_s": 0.4, "error": "Timeout waiting for sandbox gateway response"},
        {"test": "test_parallel_suite_pool", "suite": "data", "status": "pass", "duration_s": 3.1},
        {"test": "test_search_startup_ci", "suite": "search", "status": "fail", "duration_s": 0.1, "error": "Missing environment variable SEARCH_API_KEY"},
        {"test": "test_date_boundary_utc", "suite": "billing", "status": "pass", "duration_s": 0.7},
    ],
    "run-102": [
        {"test": "test_checkout_price_empty_cache", "suite": "checkout", "status": "fail", "duration_s": 1.1, "error": "NullPointerException in checkout pricing after cache miss"},
        {"test": "test_payment_retry_sandbox", "suite": "payments", "status": "pass", "duration_s": 0.3},
        {"test": "test_parallel_suite_pool", "suite": "data", "status": "fail", "duration_s": 2.9, "error": "Connection pool timeout: no connection available after 30s"},
        {"test": "test_search_startup_ci", "suite": "search", "status": "fail", "duration_s": 0.1, "error": "Missing environment variable SEARCH_API_KEY"},
        {"test": "test_date_boundary_utc", "suite": "billing", "status": "pass", "duration_s": 0.7},
    ],
    "run-103": [
        {"test": "test_checkout_price_empty_cache", "suite": "checkout", "status": "fail", "duration_s": 1.3, "error": "NullPointerException in checkout pricing after cache miss"},
        {"test": "test_payment_retry_sandbox", "suite": "payments", "status": "pass", "duration_s": 0.2},
        {"test": "test_parallel_suite_pool", "suite": "data", "status": "pass", "duration_s": 3.0},
        {"test": "test_search_startup_ci", "suite": "search", "status": "fail", "duration_s": 0.1, "error": "Missing environment variable SEARCH_API_KEY"},
        {"test": "test_date_boundary_utc", "suite": "billing", "status": "fail", "duration_s": 0.8, "error": "AssertionError: expected 2026-12-09 got 2026-12-08 in date boundary check"},
    ],
    "run-104": [
        {"test": "test_checkout_price_empty_cache", "suite": "checkout", "status": "fail", "duration_s": 1.2, "error": "NullPointerException in checkout pricing after cache miss"},
        {"test": "test_payment_retry_sandbox", "suite": "payments", "status": "fail", "duration_s": 0.4, "error": "Timeout waiting for sandbox gateway response"},
        {"test": "test_parallel_suite_pool", "suite": "data", "status": "fail", "duration_s": 2.8, "error": "Connection pool timeout: no connection available after 30s"},
        {"test": "test_search_startup_ci", "suite": "search", "status": "fail", "duration_s": 0.1, "error": "Missing environment variable SEARCH_API_KEY"},
        {"test": "test_date_boundary_utc", "suite": "billing", "status": "pass", "duration_s": 0.7},
    ],
    "run-105": [
        {"test": "test_checkout_price_empty_cache", "suite": "checkout", "status": "fail", "duration_s": 1.2, "error": "NullPointerException in checkout pricing after cache miss"},
        {"test": "test_payment_retry_sandbox", "suite": "payments", "status": "pass", "duration_s": 0.3},
        {"test": "test_parallel_suite_pool", "suite": "data", "status": "pass", "duration_s": 3.2},
        {"test": "test_search_startup_ci", "suite": "search", "status": "fail", "duration_s": 0.1, "error": "Missing environment variable SEARCH_API_KEY"},
        {"test": "test_date_boundary_utc", "suite": "billing", "status": "pass", "duration_s": 0.7},
    ],
    "run-106": [
        {"test": "test_checkout_price_empty_cache", "suite": "checkout", "status": "fail", "duration_s": 1.2, "error": "NullPointerException in checkout pricing after cache miss"},
        {"test": "test_payment_retry_sandbox", "suite": "payments", "status": "fail", "duration_s": 0.5, "error": "Timeout waiting for sandbox gateway response"},
        {"test": "test_parallel_suite_pool", "suite": "data", "status": "fail", "duration_s": 2.7, "error": "Connection pool timeout: no connection available after 30s"},
        {"test": "test_search_startup_ci", "suite": "search", "status": "fail", "duration_s": 0.1, "error": "Missing environment variable SEARCH_API_KEY"},
        {"test": "test_date_boundary_utc", "suite": "billing", "status": "pass", "duration_s": 0.7},
    ],
}

# The newest run, used by the demo and the CI gate example.
LATEST_RUN_ID = "run-106"


def known_fix_docs():
    """(doc_id, text, metadata) triples for indexing the knowledge base."""
    docs = []
    for doc_id, title, body in KNOWN_FIXES:
        docs.append((doc_id, f"{title}. {body}", {"title": title, "body": body}))
    return docs


def flatten_history(history=None):
    """All test results across runs, oldest run first, each tagged with run_id."""
    history = RUN_HISTORY if history is None else history
    flat = []
    for run_id in sorted(history):
        for result in history[run_id]:
            row = dict(result)
            row["run_id"] = run_id
            flat.append(row)
    return flat
