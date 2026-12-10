"""Tests for the JAMStack / headless-CMS layer (AT&T R-129355 update)."""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from website_platform.jamstack import (  # noqa: E402
    PublishingWorkflow,
    check_accessibility,
    prerender_page,
    responsive_srcset,
    validate_block,
    validate_page,
)

SHOP_PAGE = {
    "slug": "shop-phones",
    "title": "Shop phones",
    "blocks": [
        {"type": "hero", "heading": "Shop phones",
         "body": "Prepaid plans with no annual contract."},
        {"type": "product_grid", "heading": "Featured phones", "products": [
            {"sku": "PH-001", "name": "Demo Phone A", "price_cents": 4999},
            {"sku": "PH-002", "name": "Demo Phone B", "price_cents": 12999},
        ]},
        {"type": "image", "src": "/img/store.jpg", "alt": "Storefront display"},
        {"type": "cta", "label": "See all prepaid plans", "href": "/plans"},
    ],
}


def test_valid_page_passes_content_model():
    assert validate_page(SHOP_PAGE) == []


def test_unknown_block_type_rejected():
    assert validate_block({"type": "carousel"}) == [
        "unknown block type: 'carousel'"]


def test_missing_required_field_flagged():
    errors = validate_block({"type": "image", "src": "/x.jpg"})
    assert errors == ["image block missing required field: alt"]


def test_product_grid_validates_products():
    block = {"type": "product_grid", "heading": "Phones",
             "products": [{"sku": "A", "name": "B", "price_cents": -1}]}
    assert "product price_cents must be >= 0" in validate_block(block)


def test_javascript_cta_href_rejected():
    block = {"type": "cta", "label": "Go", "href": "javascript:alert(1)"}
    assert validate_block(block) == ["cta href must not use javascript: URLs"]


def test_bad_slug_and_empty_blocks_flagged():
    errors = validate_page({"slug": "Shop Phones!", "title": "x", "blocks": []})
    assert any("slug" in e for e in errors)
    assert any("at least one block" in e for e in errors)


def test_publishing_workflow_happy_path():
    workflow = PublishingWorkflow()
    assert workflow.save_draft(SHOP_PAGE) == 1
    assert workflow.published_page("shop-phones") is None
    assert workflow.transition("shop-phones", "in_review") == (True, "in_review")
    assert workflow.transition("shop-phones", "published") == (True, "published")
    assert workflow.published_page("shop-phones")["title"] == "Shop phones"


def test_publishing_blocks_invalid_page_and_illegal_jump():
    workflow = PublishingWorkflow()
    workflow.save_draft({"slug": "bad", "title": "", "blocks": []})
    ok, reason = workflow.transition("bad", "published")  # draft -> published
    assert not ok and "cannot move" in reason
    ok, reason = workflow.transition("bad", "in_review")
    assert not ok and "title" in reason


def test_redraft_bumps_version_and_unpublishes():
    workflow = PublishingWorkflow()
    workflow.save_draft(SHOP_PAGE)
    workflow.transition("shop-phones", "in_review")
    workflow.transition("shop-phones", "published")
    assert workflow.save_draft(SHOP_PAGE) == 2
    assert workflow.published_page("shop-phones") is None


def test_prerender_produces_semantic_html5():
    markup = prerender_page(SHOP_PAGE)
    assert markup.startswith("<!DOCTYPE html>")
    assert '<html lang="en">' in markup
    assert "<main>" in markup and "<h1>Shop phones</h1>" in markup
    assert "$49.99" in markup and "$129.99" in markup
    assert 'alt="Storefront display"' in markup
    assert 'loading="lazy"' in markup


def test_prerender_escapes_cms_content():
    page = {"slug": "x", "title": "<script>alert(1)</script>", "blocks": [
        {"type": "hero", "heading": "A & B", "body": "<b>bold</b>"}]}
    markup = prerender_page(page)
    assert "<script>alert(1)</script>" not in markup
    assert "A &amp; B" in markup and "&lt;b&gt;bold&lt;/b&gt;" in markup


def test_prerender_rejects_invalid_page():
    with pytest.raises(ValueError):
        prerender_page({"slug": "x", "title": "t", "blocks": [{"type": "nope"}]})


def test_prerendered_shop_page_passes_accessibility_checks():
    assert check_accessibility(prerender_page(SHOP_PAGE)) == []


def test_accessibility_catches_common_violations():
    bad = ('<html><body><h1>One</h1><h3>Skip</h3><img src="/x.jpg">'
           '<a href="/y">click here</a><button></button>'
           '<div tabindex="3"></div></body></html>')
    violations = check_accessibility(bad)
    joined = " | ".join(violations)
    assert "lang" in joined
    assert "landmark" in joined
    assert "h1 -> h3" in joined
    assert "alt" in joined
    assert "not descriptive" in joined
    assert "button has no accessible name" in joined
    assert "tabindex" in joined


def test_accessibility_requires_single_h1():
    markup = ('<html lang="en"><body><header></header><main>'
              "<h1>A</h1><h1>B</h1></main><footer></footer></body></html>")
    assert any("exactly one h1" in v for v in check_accessibility(markup))


def test_responsive_srcset():
    assert responsive_srcset("/img/hero.jpg", widths=(320, 640)) == (
        "/img/hero-320w.jpg 320w, /img/hero-640w.jpg 640w")
    with pytest.raises(ValueError):
        responsive_srcset("/img/hero")
