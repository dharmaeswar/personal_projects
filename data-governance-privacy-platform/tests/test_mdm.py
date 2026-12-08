"""Tests for master data management: matching, survivorship, masking."""

from datetime import datetime

import pytest

from governance.mdm import (
    MDMEngine,
    SourceRecord,
    name_similarity,
    normalize_key,
    normalize_text,
    records_match,
)


def _rec(system, rid, fields, updated=None):
    return SourceRecord(system, rid, fields=fields,
                        updated_at=updated or datetime(2026, 12, 1, 9, 0))


def test_normalize_text_strips_case_and_punctuation():
    assert normalize_text("  Alicia  GOMEZ! ") == "alicia gomez"


def test_normalize_key_removes_separators():
    assert normalize_key("123-45-6789") == "123456789"
    assert normalize_key(" Alicia.Gomez@Example.com ") == "aliciagomezexamplecom"


def test_name_similarity_identical_and_different():
    assert name_similarity("Alicia Gomez", "alicia gomez") == 1.0
    assert name_similarity("Alicia Gomez", "Brian Chen") < 0.5


def test_exact_ssn_match():
    a = _rec("Snowflake", "A", {"ssn": "123-45-6789"})
    b = _rec("S3", "B", {"ssn": "123456789"})
    assert records_match(a, b) == "exact ssn match"


def test_exact_email_match_case_insensitive():
    a = _rec("Snowflake", "A", {"email": "A@Example.com"})
    b = _rec("S3", "B", {"email": "a@example.com"})
    assert records_match(a, b) == "exact email match"


def test_fuzzy_name_plus_dob_match():
    a = _rec("Snowflake", "A", {"full_name": "Alicia Gomez",
                                "date_of_birth": "1988-04-12"})
    b = _rec("Postgres", "B", {"full_name": "Alicia Gomezz",
                               "date_of_birth": "1988-04-12"})
    assert records_match(a, b) == "fuzzy name + date-of-birth match"


def test_fuzzy_match_needs_same_dob():
    a = _rec("Snowflake", "A", {"full_name": "Alicia Gomez",
                                "date_of_birth": "1988-04-12"})
    b = _rec("Postgres", "B", {"full_name": "Alicia Gomez",
                               "date_of_birth": "1975-11-30"})
    assert records_match(a, b) is None


def test_conflicting_ssn_blocks_fuzzy_match():
    a = _rec("Snowflake", "A", {"full_name": "Alicia Gomez",
                                "date_of_birth": "1988-04-12",
                                "ssn": "123-45-6789"})
    b = _rec("Postgres", "B", {"full_name": "Alicia Gomez",
                               "date_of_birth": "1988-04-12",
                               "ssn": "111-22-3333"})
    assert records_match(a, b) is None


def test_no_match_for_unrelated_records():
    a = _rec("Snowflake", "A", {"full_name": "Brian Chen",
                                "date_of_birth": "1991-07-23"})
    b = _rec("S3", "B", {"full_name": "Dana Okafor",
                         "date_of_birth": "1985-02-14"})
    assert records_match(a, b) is None


def test_cluster_groups_transitively():
    # A matches B on SSN; B matches C on email; A and C never compare
    # directly, but all three are one entity.
    a = _rec("Snowflake", "A", {"ssn": "123-45-6789"})
    b = _rec("S3", "B", {"ssn": "123-45-6789", "email": "x@example.com"})
    c = _rec("Postgres", "C", {"email": "x@example.com"})
    engine = MDMEngine()
    clusters = engine.cluster([a, b, c])
    assert len(clusters) == 1
    assert [r.record_id for r in clusters[0]] == ["A", "B", "C"]


def test_cluster_keeps_different_people_apart():
    a = _rec("Snowflake", "A", {"ssn": "123-45-6789"})
    b = _rec("S3", "B", {"ssn": "987-65-4321"})
    engine = MDMEngine()
    assert len(engine.cluster([a, b])) == 2


def test_survivorship_highest_priority_source_wins():
    old = _rec("Postgres", "PG-1", {"phone": "555-1"},
               updated=datetime(2026, 12, 5, 9, 0))
    new = _rec("Snowflake", "SF-1", {"phone": "555-2"},
               updated=datetime(2026, 12, 1, 9, 0))
    golden = MDMEngine().merge([old, new])
    assert golden.fields["phone"] == "555-2"
    assert golden.provenance["phone"] == ("Snowflake", "SF-1")


def test_survivorship_tie_breaks_to_most_recent():
    older = _rec("S3", "S3-1", {"phone": "555-1"},
                 updated=datetime(2026, 12, 1, 9, 0))
    newer = _rec("S3", "S3-2", {"phone": "555-2"},
                 updated=datetime(2026, 12, 3, 9, 0))
    golden = MDMEngine().merge([older, newer])
    assert golden.fields["phone"] == "555-2"
    assert golden.provenance["phone"] == ("S3", "S3-2")


def test_merge_records_match_reasons():
    a = _rec("Snowflake", "A", {"ssn": "123-45-6789"})
    b = _rec("S3", "B", {"ssn": "123-45-6789"})
    engine = MDMEngine()
    engine.cluster([a, b])
    golden = engine.merge([a, b])
    assert golden.match_reasons == ["A ~ B: exact ssn match"]
    assert golden.source_record_ids == ["A", "B"]
    assert golden.golden_id == "G-A"


def test_golden_record_view_masks_ssn_for_analyst():
    record = _rec("Snowflake", "A", {"ssn": "123-45-6789",
                                     "full_name": "Alicia Gomez"})
    golden = MDMEngine().merge([record])
    view = golden.view("analyst")
    assert view["ssn"] != "123-45-6789"
    assert view["full_name"] == "Alicia Gomez"


def test_golden_record_view_keeps_ssn_for_admin():
    record = _rec("Snowflake", "A", {"ssn": "123-45-6789"})
    golden = MDMEngine().merge([record])
    assert golden.view("admin")["ssn"] == "123-45-6789"


def test_run_stats_count_merges():
    records = [
        _rec("Snowflake", "A", {"ssn": "123-45-6789"}),
        _rec("S3", "B", {"ssn": "123-45-6789"}),
        _rec("Snowflake", "C", {"ssn": "987-65-4321"}),
    ]
    golden, stats = MDMEngine().run(records)
    assert stats == {"source_records": 3, "clusters": 2, "golden_records": 2,
                     "records_merged": 1, "multi_source_clusters": 1,
                     "fields_with_provenance": 2}
    assert len(golden) == 2
