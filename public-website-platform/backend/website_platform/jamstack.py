"""JAMStack / headless-CMS layer for the public website platform.

December 2026 update for AT&T (Cricket Wireless) Senior Software
Engineering R-129355: customer-facing e-commerce web experiences built
with HTML5/CSS3/TypeScript/JavaScript, JAMStack (JavaScript + APIs +
Markup), headless CMS content modeling, composable pages, controlled
publishing, and accessibility (a11y) checks in delivery.

Honest scope: this is a Python model of those delivery patterns at
single-machine scale, in Dharma's verified language. It validates CMS
content models, composes pages from reusable blocks, pre-renders
semantic HTML5 markup (the "Markup" leg of JAMStack), and runs
accessibility checks over the result. It does not claim production
TypeScript, a commercial headless CMS, or a live e-commerce site.
Synthetic data only.
"""

import html
import re

# Reusable content models: block type -> required fields. A headless CMS
# stores content against a model like this; the frontend only renders
# blocks that validate, so a bad publish can never break a page.
CONTENT_MODELS = {
    "hero": {"heading", "body"},
    "text": {"heading", "body"},
    "product_grid": {"heading", "products"},
    "cta": {"label", "href"},
    "image": {"src", "alt"},
}

_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_VAGUE_LINK_TEXT = {"click here", "here", "more", "link", "read more"}


def validate_block(block):
    """Return a list of content-model errors for one CMS block."""
    if not isinstance(block, dict):
        return ["block is not an object"]
    kind = block.get("type")
    if kind not in CONTENT_MODELS:
        return ["unknown block type: %r" % (kind,)]
    errors = []
    for field in sorted(CONTENT_MODELS[kind]):
        if not block.get(field):
            errors.append("%s block missing required field: %s" % (kind, field))
    if kind == "product_grid" and block.get("products"):
        for product in block["products"]:
            for field in ("sku", "name", "price_cents"):
                if product.get(field) in (None, ""):
                    errors.append("product missing field: %s" % field)
            if product.get("price_cents", 0) < 0:
                errors.append("product price_cents must be >= 0")
    if kind == "cta" and block.get("href", "").startswith("javascript:"):
        errors.append("cta href must not use javascript: URLs")
    return errors


def validate_page(page):
    """Validate a composable page: slug, title, and every block."""
    errors = []
    if not _SLUG_RE.match(page.get("slug", "")):
        errors.append("slug must be lowercase words joined by hyphens")
    if not page.get("title"):
        errors.append("page missing title")
    blocks = page.get("blocks")
    if not isinstance(blocks, list) or not blocks:
        errors.append("page needs at least one block")
        return errors
    for index, block in enumerate(blocks):
        for error in validate_block(block):
            errors.append("block %d: %s" % (index, error))
    return errors


class PublishingWorkflow:
    """Controlled publishing: draft -> in_review -> published.

    Only published pages are served to the frontend/API, mirroring a
    headless CMS where content stakeholders approve before release.
    Invalid pages cannot leave draft.
    """

    TRANSITIONS = {"draft": {"in_review"}, "in_review": {"published", "draft"},
                   "published": {"draft"}}

    def __init__(self):
        self._pages = {}  # slug -> {"page": dict, "state": str, "version": int}

    def save_draft(self, page):
        slug = page.get("slug", "")
        entry = self._pages.get(slug)
        version = (entry["version"] + 1) if entry else 1
        self._pages[slug] = {"page": page, "state": "draft", "version": version}
        return version

    def transition(self, slug, target):
        entry = self._pages.get(slug)
        if entry is None:
            return False, "unknown page"
        if target not in self.TRANSITIONS[entry["state"]]:
            return False, "cannot move %s -> %s" % (entry["state"], target)
        if target in ("in_review", "published"):
            errors = validate_page(entry["page"])
            if errors:
                return False, "; ".join(errors)
        entry["state"] = target
        return True, entry["state"]

    def published_page(self, slug):
        entry = self._pages.get(slug)
        if entry is None or entry["state"] != "published":
            return None
        return entry["page"]


def _esc(value):
    return html.escape(str(value), quote=True)


def _render_block(block, is_first):
    kind = block["type"]
    if kind == "hero":
        level = 1 if is_first else 2
        return ("<section class=\"hero\"><h%d>%s</h%d><p>%s</p></section>"
                % (level, _esc(block["heading"]), level, _esc(block["body"])))
    if kind == "text":
        return ("<section><h2>%s</h2><p>%s</p></section>"
                % (_esc(block["heading"]), _esc(block["body"])))
    if kind == "product_grid":
        items = "".join(
            "<li data-sku=\"%s\"><span class=\"name\">%s</span> "
            "<span class=\"price\">$%.2f</span></li>"
            % (_esc(p["sku"]), _esc(p["name"]), p["price_cents"] / 100.0)
            for p in block["products"])
        return ("<section aria-label=\"%s\"><h2>%s</h2><ul>%s</ul></section>"
                % (_esc(block["heading"]), _esc(block["heading"]), items))
    if kind == "cta":
        return "<p><a class=\"cta\" href=\"%s\">%s</a></p>" % (
            _esc(block["href"]), _esc(block["label"]))
    if kind == "image":
        return "<figure><img src=\"%s\" alt=\"%s\" loading=\"lazy\"></figure>" % (
            _esc(block["src"]), _esc(block["alt"]))
    raise ValueError("unknown block type: %r" % (kind,))


def prerender_page(page, lang="en"):
    """Pre-render a validated page to static semantic HTML5 markup.

    This is the JAMStack build step in miniature: markup is generated
    ahead of time from CMS content, so the CDN serves finished HTML and
    JavaScript only enhances it. Raises ValueError on invalid content.
    """
    errors = validate_page(page)
    if errors:
        raise ValueError("; ".join(errors))
    body = "\n".join(_render_block(block, index == 0)
                     for index, block in enumerate(page["blocks"]))
    return ("<!DOCTYPE html>\n<html lang=\"%s\">\n<head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
            "<title>%s</title></head>\n<body><header></header><main>\n%s\n</main>"
            "<footer></footer></body>\n</html>\n"
            % (_esc(lang), _esc(page["title"]), body))


def check_accessibility(markup):
    """Return a11y violations in pre-rendered markup.

    Checks the delivery-time rules the role names: semantic HTML,
    accessible interaction patterns, alt text, descriptive link text,
    a single h1 with no skipped heading levels, landmarks, and lang.
    """
    violations = []
    if not re.search(r"<html[^>]+lang=\"[^\"]+\"", markup):
        violations.append("html element missing lang attribute")
    for landmark in ("header", "main", "footer"):
        if "<%s" % landmark not in markup:
            violations.append("missing <%s> landmark" % landmark)
    headings = [int(level) for level in re.findall(r"<h([1-6])[\s>]", markup)]
    if headings.count(1) != 1:
        violations.append("page must have exactly one h1, found %d"
                          % headings.count(1))
    for previous, current in zip(headings, headings[1:]):
        if current > previous + 1:
            violations.append("heading level skips h%d -> h%d"
                              % (previous, current))
    for img in re.findall(r"<img[^>]*>", markup):
        alt = re.search(r"alt=\"([^\"]*)\"", img)
        if alt is None or not alt.group(1).strip():
            violations.append("img missing non-empty alt text: %s" % img)
    for href, text in re.findall(r"<a[^>]+href=\"([^\"]*)\"[^>]*>(.*?)</a>",
                                 markup, re.S):
        label = re.sub(r"<[^>]+>", "", text).strip()
        if not label:
            violations.append("link to %s has no accessible name" % href)
        elif label.lower() in _VAGUE_LINK_TEXT:
            violations.append("link text %r is not descriptive" % label)
    for button in re.findall(r"<button[^>]*>(.*?)</button>", markup, re.S):
        if not re.sub(r"<[^>]+>", "", button).strip():
            violations.append("button has no accessible name")
    if re.search(r"tabindex=\"[1-9]", markup):
        violations.append("positive tabindex breaks keyboard tab order")
    return violations


def responsive_srcset(src, widths=(320, 640, 960, 1280)):
    """Build a srcset so browsers pick a right-sized image per device."""
    if "." not in src:
        raise ValueError("src needs a file extension")
    stem, ext = src.rsplit(".", 1)
    return ", ".join("%s-%dw.%s %dw" % (stem, w, ext, w) for w in widths)
