from mfe.tokens import DesignTokens, contrast_ratio


def test_contrast_black_on_white_is_max():
    assert contrast_ratio("#000000", "#ffffff") == 21.0


def test_contrast_same_colour_is_one():
    assert contrast_ratio("#336699", "#336699") == 1.0


def test_contrast_is_symmetric():
    assert contrast_ratio("#1a1a1a", "#ffffff") == contrast_ratio("#ffffff", "#1a1a1a")


def test_valid_tokens_pass():
    tokens = DesignTokens(
        colors={"text": "#1a1a1a", "surface": "#ffffff"},
        spacing={"md": 16},
        font_sizes={"body": 14},
    )
    assert tokens.validate() == []


def test_bad_hex_rejected():
    tokens = DesignTokens(colors={"text": "black"})
    assert any("not #rrggbb" in e for e in tokens.validate())


def test_spacing_must_be_multiple_of_four():
    tokens = DesignTokens(spacing={"odd": 10})
    assert any("multiple of 4" in e for e in tokens.validate())


def test_font_size_bounds():
    tokens = DesignTokens(font_sizes={"tiny": 8, "huge": 72})
    errors = tokens.validate()
    assert len(errors) == 2


def test_low_contrast_flagged():
    tokens = DesignTokens(colors={"muted": "#999999", "surface": "#ffffff"})
    violations = tokens.text_contrast_violations([("muted", "surface", False)])
    assert len(violations) == 1
    assert "below 4.5" in violations[0]


def test_large_text_threshold_is_lower():
    # #8a8a8a on white is ~3.45: below the normal-text 4.5 bar but above
    # the large-text 3.0 bar, so it passes only as large text.
    tokens = DesignTokens(colors={"muted": "#8a8a8a", "surface": "#ffffff"})
    assert tokens.text_contrast_violations([("muted", "surface", True)]) == []
    assert len(tokens.text_contrast_violations([("muted", "surface", False)])) == 1


def test_missing_token_reported():
    tokens = DesignTokens(colors={"surface": "#ffffff"})
    violations = tokens.text_contrast_violations([("text", "surface", False)])
    assert violations == ["missing foreground token 'text'"]
