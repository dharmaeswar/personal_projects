import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest

from genai_pipeline import analytics, ingest, seed


@pytest.fixture()
def db_path(tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    seed.generate(str(data_dir))
    db = tmp_path / "warehouse.db"
    ingest.ingest(str(data_dir), str(db))
    return str(db)


@pytest.fixture()
def mart_rows(db_path):
    return analytics.build_marts(db_path)["claims_mart"]
