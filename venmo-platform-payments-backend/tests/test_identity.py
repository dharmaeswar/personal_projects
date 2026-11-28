import pytest
from decimal import Decimal

from venmo.identity import IdentityStore, VerificationLevel


@pytest.fixture
def store():
    return IdentityStore()


def test_register_happy_path(store):
    user = store.register("Alice Example", "alice@example.com", "+17165550101")
    assert user.user_id.startswith("usr_")
    assert user.level == VerificationLevel.UNVERIFIED
    assert user.daily_limit() == Decimal("299.99")
    assert store.count() == 1


def test_register_rejects_bad_email(store):
    with pytest.raises(ValueError, match="invalid email"):
        store.register("Bob", "not-an-email", "+17165550102")


def test_register_rejects_bad_phone(store):
    with pytest.raises(ValueError, match="E.164"):
        store.register("Bob", "bob@example.com", "7165550102")


def test_register_rejects_duplicate_email(store):
    store.register("Alice", "alice@example.com", "+17165550101")
    with pytest.raises(ValueError, match="already registered"):
        store.register("Alice 2", "ALICE@example.com", "+17165550103")


def test_verify_standard_with_one_document(store):
    user = store.register("Alice", "alice@example.com", "+17165550101")
    upgraded = store.verify(user.user_id, ["drivers_license"])
    assert upgraded.level == VerificationLevel.STANDARD
    assert upgraded.daily_limit() == Decimal("2999.99")


def test_verify_verified_needs_two_documents_including_ssn(store):
    user = store.register("Alice", "alice@example.com", "+17165550101")
    store.verify(user.user_id, ["drivers_license"])
    upgraded = store.verify(user.user_id, ["drivers_license", "ssn_last4"])
    assert upgraded.level == VerificationLevel.VERIFIED
    assert upgraded.daily_limit() == Decimal("10000.00")


def test_verify_two_documents_without_ssn_stays_standard(store):
    user = store.register("Alice", "alice@example.com", "+17165550101")
    store.verify(user.user_id, ["drivers_license"])
    upgraded = store.verify(user.user_id, ["drivers_license", "passport"])
    assert upgraded.level == VerificationLevel.STANDARD


def test_verify_rejects_unknown_document(store):
    user = store.register("Alice", "alice@example.com", "+17165550101")
    with pytest.raises(ValueError, match="unaccepted documents"):
        store.verify(user.user_id, ["library_card"])


def test_get_unknown_user(store):
    with pytest.raises(KeyError):
        store.get("usr_999999")
