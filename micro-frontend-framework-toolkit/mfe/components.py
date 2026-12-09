"""Component contracts: props schemas plus accessibility rules.

Every shared component ships a contract: the props it accepts, which
are required, and the accessibility behaviour it guarantees. The
framework validates an instance against its contract before the
component is allowed to render in a tenant — a missing required prop, a
wrong prop type, an icon-only button without an accessible label, or an
image without alt text is a hard error, not a runtime surprise.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# JSON-schema-style prop types the framework understands.
PROP_TYPES = {"string", "number", "boolean", "array", "object"}


@dataclass(frozen=True)
class ComponentSpec:
    """The published contract for one shared component."""

    name: str
    props: dict[str, str] = field(default_factory=dict)
    required: list[str] = field(default_factory=list)
    role: str = ""  # e.g. "button", "img", "link", "input"
    icon_only: bool = False

    def validate_spec(self) -> list[str]:
        errors: list[str] = []
        if not self.name:
            errors.append("component name must not be empty")
        for prop, ptype in self.props.items():
            if ptype not in PROP_TYPES:
                errors.append(f"prop {prop!r} has unknown type {ptype!r}")
        for prop in self.required:
            if prop not in self.props:
                errors.append(f"required prop {prop!r} is not declared")
        return errors


def _type_ok(value: object, ptype: str) -> bool:
    if ptype == "string":
        return isinstance(value, str)
    if ptype == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if ptype == "boolean":
        return isinstance(value, bool)
    if ptype == "array":
        return isinstance(value, list)
    if ptype == "object":
        return isinstance(value, dict)
    return False


def validate_instance(spec: ComponentSpec, props: dict) -> list[str]:
    """Validate one component instance against its contract."""
    errors = spec.validate_spec()
    for prop in spec.required:
        if prop not in props:
            errors.append(f"missing required prop {prop!r} for {spec.name!r}")
    for prop, value in props.items():
        if prop not in spec.props:
            errors.append(f"unknown prop {prop!r} for {spec.name!r}")
        elif not _type_ok(value, spec.props[prop]):
            errors.append(
                f"prop {prop!r} for {spec.name!r} must be "
                f"{spec.props[prop]}, got {type(value).__name__}"
            )
    # Accessibility rules.
    if spec.role == "button" and spec.icon_only and not props.get("aria-label"):
        errors.append(
            f"icon-only button {spec.name!r} needs an aria-label "
            "so screen readers can name it"
        )
    if spec.role == "img" and "alt" not in props:
        errors.append(f"image {spec.name!r} needs alt text")
    if spec.role in {"button", "link", "input"} and props.get("tabIndex") == -1:
        errors.append(
            f"interactive {spec.name!r} must not remove itself from "
            "keyboard tab order (tabIndex -1)"
        )
    return errors
