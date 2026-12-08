import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dataflow import sources  # noqa: E402


@pytest.fixture
def tmp_files(tmp_path):
    csv_path = tmp_path / "in.csv"
    csv_path.write_text("record_id,patient_id,value\nA1,PAT-1,10\nA2,PAT-2,20\n")
    jsonl_path = tmp_path / "in.jsonl"
    jsonl_path.write_text('{"record_id": "B1", "patient_id": "PAT-1"}\nnot json\n')
    return tmp_path


def test_read_csv_flat_file(tmp_files):
    records, errors = sources.read_flat_file(str(tmp_files / "in.csv"), "csv-feed")
    assert len(records) == 2
    assert errors == []
    assert records[0]["_source"] == "csv-feed"
    assert records[0]["patient_id"] == "PAT-1"


def test_read_jsonl_reports_bad_line(tmp_files):
    records, errors = sources.read_flat_file(str(tmp_files / "in.jsonl"), "jsonl-feed")
    assert len(records) == 1
    assert len(errors) == 1
    assert errors[0]["line"] == 2
    assert "bad JSON" in errors[0]["reason"]


def test_read_unsupported_type(tmp_files):
    with pytest.raises(sources.SourceError):
        sources.read_flat_file(str(tmp_files / "in.xml"), "xml-feed")


def test_rest_client_paginates_all_pages():
    pages = [{"items": [{"id": 1}], "next_page_token": "p2"},
             {"items": [{"id": 2}, {"id": 3}], "next_page_token": None}]
    client = sources.PaginatedRestClient(pages)
    records = client.fetch_all("api")
    assert [r["id"] for r in records] == [1, 2, 3]
    assert records[0]["_source"] == "api"


def test_rest_client_retries_transient_failure():
    pages = [{"items": [{"id": 1}], "next_page_token": "p2"},
             {"items": [{"id": 2}], "next_page_token": None}]
    client = sources.PaginatedRestClient(pages, fail_on_page=1)
    records = client.fetch_all("api")
    assert len(records) == 2
    assert client.retries_used == 1


def test_rest_client_gives_up_after_retries():
    # max_retries=0: the first transient failure is not retried.
    pages = [{"items": [{"id": 1}], "next_page_token": None}]
    client = sources.PaginatedRestClient(pages, fail_on_page=0, max_retries=0)
    with pytest.raises(sources.SourceError):
        client.fetch_all("api")
    assert client.retries_used == 1


def test_load_rest_fixture(tmp_path):
    fixture = tmp_path / "pages.json"
    fixture.write_text(json.dumps([{"items": [{"id": 9}], "next_page_token": None}]))
    pages = sources.load_rest_fixture(str(fixture))
    assert pages[0]["items"][0]["id"] == 9
