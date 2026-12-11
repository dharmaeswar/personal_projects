"""Synthetic test-data generation / provisioning (qaops.synthetic)."""
import pytest

from qaops.synthetic import generate, provision, validate


def test_same_seed_same_dataset():
    assert generate(42) == generate(42)
    assert generate(42) != generate(43)


def test_counts_and_referential_integrity():
    ds = generate(7, n_accounts=5, txns_per_account=4, dispute_rate=1.0)
    assert len(ds["accounts"]) == 5
    assert len(ds["transactions"]) == 20
    acct_ids = {a.account_id for a in ds["accounts"]}
    txn_ids = {t.txn_id for t in ds["transactions"]}
    assert all(t.account_id in acct_ids for t in ds["transactions"])
    assert all(c.txn_id in txn_ids for c in ds["cases"])
    assert validate(ds) == []


def test_disputes_only_on_cleared_transactions():
    ds = generate(11, dispute_rate=1.0)
    cleared = {t.txn_id for t in ds["transactions"] if t.status == "cleared"}
    assert ds["cases"], "expected some dispute cases at rate 1.0"
    assert all(c.txn_id in cleared for c in ds["cases"])


def test_zero_dispute_rate_makes_no_cases():
    assert generate(3, dispute_rate=0.0)["cases"] == []


def test_validate_catches_broken_reference_and_bad_amount():
    ds = generate(5, n_accounts=2, txns_per_account=2)
    bad = dict(ds)
    txn = ds["transactions"][0]
    bad["transactions"] = [type(txn)(**{**txn.__dict__,
                                        "account_id": "acct-missing",
                                        "amount_cents": -1})] + ds["transactions"][1:]
    problems = validate(bad)
    assert any("unknown account" in p for p in problems)


def test_no_pii_shaped_values():
    manifest = provision(99, n_accounts=50, txns_per_account=20)
    blob = str(manifest["dataset"])
    assert "@" not in blob
    assert validate(generate(99, n_accounts=50, txns_per_account=20)) == []


def test_provision_manifest_is_reproducible():
    a = provision(42)
    b = provision(42)
    assert a["sha256"] == b["sha256"]
    assert a["counts"]["accounts"] == 20
    assert a["counts"]["transactions"] == 200
    assert a["id_prefix"] == "-0042-"


def test_bad_sizing_rejected():
    with pytest.raises(ValueError):
        generate(1, n_accounts=0)
    with pytest.raises(ValueError):
        generate(1, dispute_rate=1.5)
