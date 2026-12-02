import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from iam_platform.org import Organization

HERE = os.path.dirname(os.path.abspath(__file__))


def load_org():
    with open(os.path.join(HERE, "..", "accounts.json")) as f:
        return Organization.from_dict(json.load(f))


def test_loads_org_from_json():
    org = load_org()
    assert len(org.ous) == 5
    assert len(org.accounts) == 4
    assert org.find_account("prod-comms").ou == "Workloads-Prod"


def test_ou_path():
    org = load_org()
    assert org.ou_path("Workloads-Prod") == "Root/Workloads-Prod"
    assert org.ou_path("Root") == "Root"


def test_vend_account_gets_guardrails_and_id():
    org = load_org()
    acct = org.vend_account("prod-messaging", "Workloads-Prod",
                            "prod-messaging@example.local", "comms-team")
    assert acct.account_id == "100000000005"
    assert acct.guardrails == ["require-mfa", "cloudtrail-enabled",
                               "no-public-s3", "guardduty-enabled"]
    assert org.find_account("prod-messaging") is acct


def test_vend_rejects_unknown_ou():
    org = load_org()
    with pytest.raises(ValueError, match="unknown OU"):
        org.vend_account("x", "NoSuchOU", "x@example.local", "o")


def test_vend_rejects_duplicate_name():
    org = load_org()
    with pytest.raises(ValueError, match="already exists"):
        org.vend_account("prod-comms", "Sandbox", "y@example.local", "o")


def test_vend_rejects_bad_email():
    org = load_org()
    with pytest.raises(ValueError, match="invalid account email"):
        org.vend_account("new-acct", "Sandbox", "not-an-email", "o")


def test_accounts_in_ou_sorted():
    org = load_org()
    names = [a.name for a in org.accounts_in_ou("Workloads-Dev")]
    assert names == ["dev-comms"]
    with pytest.raises(ValueError, match="unknown OU"):
        org.accounts_in_ou("Nope")


def test_guardrail_gaps_flag_prod_comms():
    org = load_org()
    gaps = dict(org.guardrail_gaps())
    assert gaps == {"prod-comms": ["guardduty-enabled"]}
