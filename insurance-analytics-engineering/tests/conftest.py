import sqlite3
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src import contracts, models, seed  # noqa: E402


@pytest.fixture(scope="module")
def schema():
    return contracts.load_schema(PROJECT_ROOT)


@pytest.fixture(scope="module")
def data():
    return seed.generate()


@pytest.fixture(scope="module")
def conn(schema, data):
    c = sqlite3.connect(":memory:")
    contracts.create_sources(c, data)
    models.run_all(c, PROJECT_ROOT)
    yield c
    c.close()
