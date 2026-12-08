"""Decision service: stateful ad decisions with a JSONL audit log.

The service owns the line items, the per-user impression counts, and the
decision log. Every ``decide`` call either serves the auction winner and
books its cost, or records an unfilled request with the reason no line
item qualified. The log is append-only JSONL so any decision can be
traced back to the request and the winner's bid.
"""

from __future__ import annotations

import json
from pathlib import Path

from .auction import select_winner
from .models import AdRequest, Decision, LineItem


class DecisionService:
    def __init__(self, line_items: list[LineItem], log_path: str | Path | None = None):
        self.line_items = {item.line_item_id: item for item in line_items}
        self.impressions: dict[str, dict[str, int]] = {}
        self.decisions: list[Decision] = []
        self.log_path = Path(log_path) if log_path else None
        if self.log_path:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            self.log_path.write_text("", encoding="utf-8")

    def decide(self, request: AdRequest, elapsed_fraction: float = 0.5) -> Decision:
        items = list(self.line_items.values())
        winner, rejections = select_winner(
            request, items, self.impressions, elapsed_fraction
        )
        if winner is None:
            reason = next(iter(rejections.values()), "no_line_items") if rejections else "no_line_items"
            decision = Decision(request.request_id, None, None, 0.0, f"unfilled:{reason}")
        else:
            price = winner.cpm_bid / 1000.0
            winner.spent += price
            user_counts = self.impressions.setdefault(request.user_id, {})
            user_counts[winner.line_item_id] = user_counts.get(winner.line_item_id, 0) + 1
            decision = Decision(
                request.request_id,
                winner.line_item_id,
                winner.campaign_id,
                round(price, 6),
                "served",
            )
        self.decisions.append(decision)
        if self.log_path:
            with self.log_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(decision.__dict__) + "\n")
        return decision

    def summary(self) -> dict:
        """Fill rate, spend, and wins per campaign over all decisions so far."""
        total = len(self.decisions)
        filled = [d for d in self.decisions if d.line_item_id is not None]
        wins: dict[str, int] = {}
        for decision in filled:
            wins[decision.campaign_id or "unknown"] = wins.get(decision.campaign_id or "unknown", 0) + 1
        return {
            "requests": total,
            "filled": len(filled),
            "unfilled": total - len(filled),
            "fill_rate": round(len(filled) / total, 4) if total else 0.0,
            "spend": round(sum(d.price for d in filled), 4),
            "wins_by_campaign": wins,
            "spend_by_line_item": {
                item_id: round(item.spent, 4) for item_id, item in self.line_items.items()
            },
        }
