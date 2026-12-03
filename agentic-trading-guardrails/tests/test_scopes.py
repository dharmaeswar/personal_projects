from trading_guardrails.scopes import Token, authorize


def test_token_with_all_scopes_passes():
    token = Token("A1", "agent-1", ["trade:place", "trade:read"])
    allowed, missing = authorize(token, ["trade:place"])
    assert allowed and missing == []


def test_missing_scope_is_denied_and_named():
    token = Token("A1", "agent-1", ["trade:read"])
    allowed, missing = authorize(token, ["trade:place", "trade:cancel"])
    assert not allowed
    assert missing == ["trade:cancel", "trade:place"]


def test_no_token_is_denied():
    allowed, missing = authorize(None, ["trade:read"])
    assert not allowed and missing == ["trade:read"]


def test_empty_scopes_denied_by_default():
    token = Token("A1", "agent-1", [])
    allowed, _ = authorize(token, ["account:read"])
    assert not allowed


def test_has_scope():
    token = Token("A1", "agent-1", ["trade:place"])
    assert token.has_scope("trade:place")
    assert not token.has_scope("trade:approve")
