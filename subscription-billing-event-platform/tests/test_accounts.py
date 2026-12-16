import asyncio

import pytest

from subscription_billing.accounts import AccountService, AsyncUsageIngestor
from subscription_billing.metering import MeteringCollector, UsageEvent


def make_service():
    svc = AccountService()
    acct = svc.create_account("acme", owner_id="u-owner", plan="pro")
    acct.add_member("u-dev", "developer")
    acct.add_member("u-view", "viewer")
    return svc, acct


def test_create_account_owner_and_roles():
    svc, acct = make_service()
    assert acct.can("u-owner", "owner")
    assert acct.can("u-dev", "developer") and not acct.can("u-dev", "admin")
    assert not acct.can("u-view", "developer")
    assert not acct.can("stranger", "viewer")


def test_bad_role_and_duplicate_member_rejected():
    _, acct = make_service()
    with pytest.raises(ValueError):
        acct.add_member("u-x", "superuser")
    with pytest.raises(ValueError):
        acct.add_member("u-dev", "viewer")


def test_set_role_needs_admin_and_keeps_last_owner():
    _, acct = make_service()
    with pytest.raises(PermissionError):
        acct.set_role("u-dev", "u-view", "admin")
    with pytest.raises(ValueError):
        acct.set_role("u-owner", "u-owner", "admin")  # last owner
    acct.set_role("u-owner", "u-dev", "admin")
    assert acct.can("u-dev", "admin")


def test_token_issue_authorize_revoke():
    svc, acct = make_service()
    secret, token = svc.issue_token(acct.account_id, "u-owner", ("usage:write",))
    assert secret.startswith("tok_") and secret not in token.secret_hash
    assert svc.authorize(secret, "usage:write").account_id == acct.account_id
    with pytest.raises(PermissionError):
        svc.authorize(secret, "billing:read")
    svc.revoke_token(secret)
    with pytest.raises(PermissionError):
        svc.authorize(secret, "usage:write")


def test_token_issue_needs_admin_and_valid_scopes():
    svc, acct = make_service()
    with pytest.raises(PermissionError):
        svc.issue_token(acct.account_id, "u-dev", ("usage:write",))
    with pytest.raises(ValueError):
        svc.issue_token(acct.account_id, "u-owner", ("root:all",))


def event(i):
    return UsageEvent(event_id=f"e{i}", customer_id="acct-0001",
                      service="compute", meter="invocations",
                      quantity=10, timestamp=1798761600)


def test_async_ingestor_dedup_and_drain():
    async def run():
        ing = AsyncUsageIngestor(maxsize=10)
        assert await ing.submit(event(1)) is True
        assert await ing.submit(event(1)) is False  # replay
        assert await ing.submit(event(2)) is True
        collector = MeteringCollector()
        processed = await ing.drain(collector, workers=2)
        return ing, processed

    ing, processed = asyncio.run(run())
    assert (ing.accepted, ing.duplicates, processed, ing.pending) == (2, 1, 2, 0)


def test_async_ingestor_backpressure():
    async def run():
        ing = AsyncUsageIngestor(maxsize=1)
        await ing.submit(event(1))
        with pytest.raises(asyncio.QueueFull):
            await ing.submit(event(2))

    asyncio.run(run())
