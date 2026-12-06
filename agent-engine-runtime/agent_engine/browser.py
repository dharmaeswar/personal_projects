"""Simulated browser harness: CDP-style commands, Playwright-style locators.

The Agent Engine JD lists "browser technologies (CDP, Playwright,
extension development, etc.)" as a core area. This module is a
deterministic simulator of that surface — it is NOT a real browser and
makes no network calls:

- `BrowserSession` holds seeded pages (URL -> title, elements, links).
  `navigate` moves between them; unknown URLs raise.
- `cdp` dispatches Chrome DevTools Protocol-style commands over the
  seeded pages: `Page.navigate`, `Runtime.evaluate` (for
  `document.title` and `document.querySelector('<sel>').textContent`),
  and `DOM.querySelector`. Unknown methods raise.
- `locator` returns a Playwright-style handle with `text_content`,
  `click`, and `fill` over the seeded DOM.
- `BrowserExtension` is the extension-development hook: extensions
  observe navigations and commands.

The point is the harness shape — command dispatch, selector handling,
extension observation, and a trace of everything the agent did in the
browser — against fixtures a test can assert on, without a browser
binary, a network, or a real page.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class SeededPage:
    url: str
    title: str
    elements: Dict[str, str] = field(default_factory=dict)
    links: List[str] = field(default_factory=list)


SEEDED_PAGES = [
    SeededPage(
        url="https://example.test/search",
        title="Example Search",
        elements={
            "input#query": "",
            "button#search": "Search",
            "h1": "Search the example catalogue",
            "a.result-1": "Refund policy",
            "a.result-2": "Shipping policy",
        },
        links=["https://example.test/refund", "https://example.test/shipping"],
    ),
    SeededPage(
        url="https://example.test/refund",
        title="Refund Policy",
        elements={
            "h1": "Refund Policy",
            "p.policy": "Refunds are issued within 30 days of purchase.",
        },
        links=["https://example.test/search"],
    ),
    SeededPage(
        url="https://example.test/shipping",
        title="Shipping Policy",
        elements={
            "h1": "Shipping Policy",
            "p.policy": "Orders ship within 2 business days.",
        },
        links=["https://example.test/search"],
    ),
]


class BrowserExtension:
    """Extension hook: observes navigations and CDP commands."""

    def __init__(self, name: str):
        self.name = name
        self.events: List[Dict[str, str]] = []

    def on_navigate(self, url: str) -> None:
        self.events.append({"event": "navigate", "url": url})

    def on_command(self, method: str) -> None:
        self.events.append({"event": "command", "method": method})


@dataclass
class Locator:
    """Playwright-style handle over one seeded element."""

    session: "BrowserSession"
    selector: str

    def text_content(self) -> str:
        page = self.session.current_page
        if self.selector not in page.elements:
            raise ValueError(
                f"no element {self.selector!r} on {page.url}")
        return page.elements[self.selector]

    def click(self) -> bool:
        self.session._record(f"click {self.selector}")
        return self.text_content() is not None

    def fill(self, value: str) -> None:
        page = self.session.current_page
        if self.selector not in page.elements:
            raise ValueError(
                f"no element {self.selector!r} on {page.url}")
        page.elements[self.selector] = value
        self.session._record(f"fill {self.selector}={value!r}")


class BrowserSession:
    """A deterministic, seeded browser session (no real browser)."""

    def __init__(self, pages: Optional[List[SeededPage]] = None):
        self._pages = {p.url: p for p in (pages or SEEDED_PAGES)}
        self.current_url: Optional[str] = None
        self.history: List[str] = []
        self.extensions: List[BrowserExtension] = []

    @property
    def current_page(self) -> SeededPage:
        if self.current_url is None:
            raise ValueError("no page loaded: call navigate first")
        return self._pages[self.current_url]

    def add_extension(self, extension: BrowserExtension) -> None:
        self.extensions.append(extension)

    def _record(self, entry: str) -> None:
        self.history.append(entry)

    def _notify_navigate(self, url: str) -> None:
        for ext in self.extensions:
            ext.on_navigate(url)

    def _notify_command(self, method: str) -> None:
        for ext in self.extensions:
            ext.on_command(method)

    def navigate(self, url: str) -> SeededPage:
        if url not in self._pages:
            raise ValueError(f"unknown seeded page {url!r}")
        self.current_url = url
        self._record(f"navigate {url}")
        self._notify_navigate(url)
        return self._pages[url]

    @property
    def title(self) -> str:
        return self.current_page.title

    def locator(self, selector: str) -> Locator:
        return Locator(session=self, selector=selector)

    def screenshot(self) -> str:
        """Simulated screenshot: a deterministic text descriptor, no pixels."""
        page = self.current_page
        return (f"simulated screenshot of {page.url} "
                f"({len(page.elements)} elements, title {page.title!r})")

    def cdp(self, method: str, params: Optional[Dict[str, object]] = None) -> Dict[str, object]:
        """Dispatch a CDP-style command over the seeded pages."""
        params = params or {}
        self._notify_command(method)
        self._record(f"cdp {method}")
        if method == "Page.navigate":
            url = str(params.get("url", ""))
            self.navigate(url)
            return {"result": {"frameId": "seeded-frame"}}
        if method == "Runtime.evaluate":
            expression = str(params.get("expression", ""))
            return {"result": {"value": self._evaluate(expression)}}
        if method == "DOM.querySelector":
            selector = str(params.get("selector", ""))
            page = self.current_page
            if selector not in page.elements:
                return {"result": {"nodeId": 0}}
            return {"result": {
                "nodeId": abs(hash(selector)) % 10_000 + 1,
                "text": page.elements[selector],
            }}
        raise ValueError(f"unsupported CDP method {method!r}")

    def _evaluate(self, expression: str) -> object:
        expression = expression.strip()
        if expression == "document.title":
            return self.title
        match = re.fullmatch(
            r"document\.querySelector\('([^']+)'\)\.textContent", expression)
        if match:
            return self.locator(match.group(1)).text_content()
        raise ValueError(f"unsupported evaluate expression {expression!r}")
