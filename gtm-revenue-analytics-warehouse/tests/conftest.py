"""Shared fixtures: a fully loaded in-memory warehouse."""
import pytest

from gtm_analytics import seed
from gtm_analytics.contracts import validate_batch
from gtm_analytics.models import run_models
from gtm_analytics.warehouse import (build_dimensions, build_facts, connect,
                                     init_warehouse, load_staging)


@pytest.fixture
def conn():
    c = connect()
    init_warehouse(c)
    for source, records in seed.all_sources():
        good, quarantined = validate_batch(source, records)
        assert quarantined == []
        load_staging(c, source, good)
    account_keys, opp_keys = build_dimensions(c)
    build_facts(c, account_keys, opp_keys)
    run_models(c)
    return c
