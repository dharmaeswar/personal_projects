"""End-to-end demo: create a consent record, render a server-driven UI
experience, update choices, hit a version conflict, then erase.

Run: python run_demo.py
"""

from __future__ import annotations

import json

from consent.experience import build_experience, validate_experience
from consent.store import ConsentStore

STORE = ConsentStore()


def main() -> None:
    record = STORE.create("demo-user-1", "EU", source="web")
    print("Created (EU defaults, all non-essential off):")
    print(json.dumps(record.to_dict()["purposes"], indent=2))

    experience = build_experience("EU", "web")
    problems = validate_experience(experience)
    print(f"\nExperience {experience['experience_id']}: "
          f"{len(experience['screens'])} screens, "
          f"validation problems: {problems or 'none'}")
    for screen in experience["screens"]:
        kinds = [c["type"] for c in screen["components"]]
        print(f"  {screen['screen_id']}: {kinds}")

    updated = STORE.update("demo-user-1",
                           {"analytics": True, "personalization": True},
                           expected_version=1, source="web")
    print(f"\nUpdated to version {updated.version}: "
          f"analytics={updated.purposes['analytics']}, "
          f"personalization={updated.purposes['personalization']}")

    try:
        STORE.update("demo-user-1", {"marketing": True}, expected_version=1)
    except Exception as exc:  # noqa: BLE001 - demo shows the conflict
        print(f"Stale update rejected as expected: {exc}")

    erased = STORE.erase("demo-user-1")
    print(f"\nErased: version {erased.version}, all purposes off: "
          f"{all(v is False for v in erased.purposes.values())}, "
          f"history entries: {len(erased.history)}")


if __name__ == "__main__":
    main()
