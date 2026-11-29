"""Server-driven UI: consent-experience definitions served as JSON.

The client renders whatever the server describes — no consent logic
lives in the client. A screen is a list of components; a component is
either a toggle bound to one purpose, a banner, explanatory text, or a
button. The server picks the experience by region and surface, so a
GDPR user on TV sees a different flow from a CCPA user on web, and a
new flow ships without a client release. All data is synthetic.
"""

from __future__ import annotations

from consent.store import KNOWN_REGIONS, KNOWN_SURFACES, PURPOSES

# Which purposes each region must show, and which default the toggle
# carries when the experience is first rendered.
REGION_PURPOSES = {
    "EU": ["analytics", "personalization", "marketing", "data_sharing", "ads"],
    "US-CA": ["analytics", "personalization", "marketing", "data_sharing", "ads"],
    "US": ["analytics", "personalization", "marketing", "data_sharing", "ads"],
}

REGION_DEFAULT_ON = {
    "EU": set(),
    "US-CA": {"analytics", "personalization", "marketing", "ads"},
    "US": {"analytics", "personalization", "marketing", "ads"},
}

PURPOSE_LABELS = {
    "analytics": "Usage analytics",
    "personalization": "Personalised recommendations",
    "marketing": "Marketing messages",
    "data_sharing": "Share data with partners",
    "ads": "Personalised ads",
}

PURPOSE_DESCRIPTIONS = {
    "analytics": "Helps us understand how the product is used so we can fix problems.",
    "personalization": "Lets us tailor recommendations to what you watch.",
    "marketing": "Lets us email you about new shows and offers.",
    "data_sharing": "Lets us share limited data with partners who help run the service.",
    "ads": "Lets us show ads matched to your interests.",
}

# TV screens show fewer toggles per screen than web/mobile because
# navigation is harder with a remote.
MAX_TOGGLES_PER_SCREEN = {"web": 5, "mobile": 3, "tv": 2}


class ExperienceError(ValueError):
    """Raised when an experience request or definition is invalid."""


def build_experience(region: str, surface: str, version: int = 1) -> dict:
    """Build the consent experience JSON for a region and surface."""
    if region not in KNOWN_REGIONS:
        raise ExperienceError(f"unknown region: {region}")
    if surface not in KNOWN_SURFACES:
        raise ExperienceError(f"unknown surface: {surface}")
    if version < 1:
        raise ExperienceError("experience version must be 1 or higher")

    purposes = REGION_PURPOSES[region]
    defaults_on = REGION_DEFAULT_ON[region]
    per_screen = MAX_TOGGLES_PER_SCREEN[surface]

    screens = [{
        "screen_id": "consent-intro",
        "title": "Your data, your choice",
        "components": [
            {"type": "text",
             "text": "Choose how we use your data. You can change this anytime in settings."},
            {"type": "button", "action": "accept_all", "label": "Accept all"},
            {"type": "button", "action": "customise", "label": "Customise choices"},
        ],
    }]
    for start in range(0, len(purposes), per_screen):
        chunk = purposes[start:start + per_screen]
        screens.append({
            "screen_id": f"consent-choices-{start // per_screen + 1}",
            "title": "Customise your choices",
            "components": [
                {"type": "toggle", "purpose": p, "label": PURPOSE_LABELS[p],
                 "description": PURPOSE_DESCRIPTIONS[p],
                 "default_on": p in defaults_on}
                for p in chunk
            ] + [{"type": "button", "action": "save", "label": "Save choices"}],
        })
    screens.append({
        "screen_id": "consent-done",
        "title": "Done",
        "components": [
            {"type": "text",
             "text": "Your choices are saved. Change them anytime in settings."},
            {"type": "button", "action": "continue", "label": "Continue"},
        ],
    })
    return {"experience_id": f"consent-{region.lower()}-{surface}",
            "region": region, "surface": surface, "version": version,
            "screens": screens}


def validate_experience(experience: dict) -> list[str]:
    """Check an experience definition; return a list of problems (empty = valid).

    Rules: every non-essential purpose appears exactly once as a toggle,
    essential is never a toggle, every toggle has a label, every screen
    has at least one component, and button actions are known.
    """
    problems: list[str] = []
    screens = experience.get("screens")
    if not isinstance(screens, list) or not screens:
        return ["experience must contain at least one screen"]
    seen: dict[str, int] = {}
    for screen in screens:
        components = screen.get("components")
        if not isinstance(components, list) or not components:
            problems.append(f"screen {screen.get('screen_id')} has no components")
            continue
        for component in components:
            ctype = component.get("type")
            if ctype == "toggle":
                purpose = component.get("purpose")
                if purpose == "essential":
                    problems.append("essential purpose must not be a toggle")
                elif purpose not in PURPOSES:
                    problems.append(f"toggle for unknown purpose: {purpose}")
                else:
                    seen[purpose] = seen.get(purpose, 0) + 1
                if not component.get("label"):
                    problems.append(f"toggle for {purpose} has no label")
            elif ctype == "button":
                if component.get("action") not in (
                        "accept_all", "customise", "save", "continue"):
                    problems.append(
                        f"unknown button action: {component.get('action')}")
            elif ctype not in ("text", "banner"):
                problems.append(f"unknown component type: {ctype}")
    for purpose in PURPOSES:
        if purpose == "essential":
            continue
        count = seen.get(purpose, 0)
        if count == 0:
            problems.append(f"purpose {purpose} has no toggle")
        elif count > 1:
            problems.append(f"purpose {purpose} appears in {count} toggles")
    return problems
