"""Design tokens: the shared framework's visual contract.

Tokens are the single source of truth for colour, spacing, and type
across tenants. The framework validates token values (hex colours,
4-point spacing scale, sane font sizes) and checks text contrast with
the WCAG relative-luminance formula, so a tenant theme can never ship
text below the AA contrast bar.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
AA_NORMAL = 4.5  # WCAG AA contrast ratio for normal text
AA_LARGE = 3.0  # WCAG AA contrast ratio for large text


def _channel(value: int) -> float:
    s = value / 255.0
    return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4


def _luminance(hex_color: str) -> float:
    r = int(hex_color[1:3], 16)
    g = int(hex_color[3:5], 16)
    b = int(hex_color[5:7], 16)
    return 0.2126 * _channel(r) + 0.7152 * _channel(g) + 0.0722 * _channel(b)


def contrast_ratio(foreground: str, background: str) -> float:
    """WCAG contrast ratio between two #rrggbb colours, rounded to 2dp."""
    lighter = max(_luminance(foreground), _luminance(background))
    darker = min(_luminance(foreground), _luminance(background))
    return round((lighter + 0.05) / (darker + 0.05), 2)


@dataclass
class DesignTokens:
    """A tenant theme: colours, spacing scale, and font sizes."""

    colors: dict[str, str] = field(default_factory=dict)
    spacing: dict[str, int] = field(default_factory=dict)
    font_sizes: dict[str, int] = field(default_factory=dict)

    def validate(self) -> list[str]:
        errors: list[str] = []
        for name, value in self.colors.items():
            if not _HEX_RE.match(value):
                errors.append(f"color token {name!r} value {value!r} is not #rrggbb")
        for name, value in self.spacing.items():
            if value <= 0 or value % 4 != 0:
                errors.append(
                    f"spacing token {name!r} value {value} must be a "
                    "positive multiple of 4"
                )
        for name, value in self.font_sizes.items():
            if not 10 <= value <= 64:
                errors.append(
                    f"font-size token {name!r} value {value} must be 10-64px"
                )
        return errors

    def text_contrast_violations(self, pairs: list[tuple[str, str, bool]]) -> list[str]:
        """Check (foreground token, background token, is_large) pairs.

        Large text needs ratio >= 3.0; normal text needs >= 4.5.
        """
        violations: list[str] = []
        for fg_token, bg_token, is_large in pairs:
            fg = self.colors.get(fg_token)
            bg = self.colors.get(bg_token)
            if fg is None:
                violations.append(f"missing foreground token {fg_token!r}")
                continue
            if bg is None:
                violations.append(f"missing background token {bg_token!r}")
                continue
            threshold = AA_LARGE if is_large else AA_NORMAL
            ratio = contrast_ratio(fg, bg)
            if ratio < threshold:
                violations.append(
                    f"text {fg_token!r} on {bg_token!r} has contrast "
                    f"{ratio}, below {threshold}"
                )
        return violations
