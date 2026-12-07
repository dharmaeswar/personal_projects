"""GitHub Copilot administration for the enterprise platform team.

The platform team administers the AI developer capabilities: which
Copilot features are available to which teams, which models and
agents are approved, who holds a paid seat, and how much the seats
are actually used. Everything is modelled on local data — no GitHub
API is called and no real licence or usage record is touched. Seat
counts and usage numbers in the demo are synthetic.
"""

from __future__ import annotations

# Copilot features the platform can switch on or off per team.
FEATURES = ("code-suggestions", "chat", "cli", "code-review", "agents")

# Models the platform has approved for enterprise use.
APPROVED_MODELS = ("gpt-5", "claude-sonnet-4.5", "gemini-2.5-pro")

# Default policy: suggestions and chat on, CLI and agents off until a
# team asks for them and the platform approves.
DEFAULT_POLICY = {
    "code-suggestions": True,
    "chat": True,
    "cli": False,
    "code-review": True,
    "agents": False,
}


class CopilotAdmin:
    """Tracks Copilot features, models, seats, and usage per team."""

    def __init__(self):
        # team -> {feature: bool}; a team with no entry uses DEFAULT_POLICY.
        self._policies = {}
        # team -> set of approved model names.
        self._models = {}
        # team -> {seat_id: {"user": ..., "active": bool}}.
        self._seats = {}
        # team -> {"suggestions": int, "acceptances": int, "chat_turns": int}.
        self._usage = {}

    # -- policies ------------------------------------------------------
    def set_feature(self, team, feature, enabled):
        """Switch one Copilot feature on or off for a team."""
        if feature not in FEATURES:
            raise ValueError(f"unknown Copilot feature: {feature!r}")
        self._policies.setdefault(team, dict(DEFAULT_POLICY))[feature] = bool(enabled)

    def feature_enabled(self, team, feature):
        """Return whether ``feature`` is on for ``team``."""
        if feature not in FEATURES:
            raise ValueError(f"unknown Copilot feature: {feature!r}")
        return self._policies.get(team, DEFAULT_POLICY).get(feature, False)

    def policy(self, team):
        """Return the full feature policy for ``team`` as a dict."""
        return dict(self._policies.get(team, DEFAULT_POLICY))

    # -- models --------------------------------------------------------
    def approve_model(self, team, model):
        """Allow ``model`` for ``team`` when it is on the approved list."""
        if model not in APPROVED_MODELS:
            raise ValueError(f"model not approved for enterprise use: {model!r}")
        self._models.setdefault(team, set()).add(model)

    def models(self, team):
        """Return the approved models for ``team``, sorted."""
        return sorted(self._models.get(team, set()))

    # -- seats ---------------------------------------------------------
    def assign_seat(self, team, seat_id, user):
        """Assign a paid Copilot seat to ``user`` on ``team``."""
        seats = self._seats.setdefault(team, {})
        if seat_id in seats and seats[seat_id]["active"]:
            raise ValueError(f"seat {seat_id!r} is already assigned on {team!r}")
        seats[seat_id] = {"user": user, "active": True}

    def revoke_seat(self, team, seat_id):
        """Revoke a seat; returns True when a live seat was revoked."""
        seats = self._seats.get(team, {})
        seat = seats.get(seat_id)
        if seat is None or not seat["active"]:
            return False
        seat["active"] = False
        return True

    def active_seats(self, team):
        """Return the number of active seats on ``team``."""
        return sum(1 for s in self._seats.get(team, {}).values() if s["active"])

    # -- usage ---------------------------------------------------------
    def record_usage(self, team, suggestions=0, acceptances=0, chat_turns=0):
        """Add synthetic usage counts for ``team`` (demo data only)."""
        usage = self._usage.setdefault(
            team, {"suggestions": 0, "acceptances": 0, "chat_turns": 0}
        )
        usage["suggestions"] += suggestions
        usage["acceptances"] += acceptances
        usage["chat_turns"] += chat_turns

    def acceptance_rate(self, team):
        """Return accepted / suggested for ``team``, or None with no data."""
        usage = self._usage.get(team)
        if not usage or usage["suggestions"] == 0:
            return None
        return round(usage["acceptances"] / usage["suggestions"], 3)

    def usage_summary(self, team):
        """Return the usage counts plus acceptance rate for ``team``."""
        usage = dict(
            self._usage.get(team, {"suggestions": 0, "acceptances": 0, "chat_turns": 0})
        )
        usage["acceptance_rate"] = self.acceptance_rate(team)
        usage["active_seats"] = self.active_seats(team)
        return usage
