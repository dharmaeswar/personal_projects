"""FreeWheel-style ad decisioning service for premium video.

A small, dependency-free Python service that picks which ad to serve for
a video ad opportunity: targeting (device, genre, geo, daypart, frequency
cap), budget pacing, and a highest-effective-bid auction, with an
append-only JSONL decision log and a fill-rate summary.

All campaigns, viewers, and requests in the demo are synthetic and
seeded (seed 42). Nothing here describes a real advertiser, campaign,
or audience, and nothing here is affiliated with FreeWheel or Comcast.
"""

from .auction import effective_bid, select_winner
from .models import AdRequest, Creative, Decision, LineItem
from .pacing import pacing_factor
from .service import DecisionService
from .targeting import is_eligible

__all__ = [
    "AdRequest",
    "Creative",
    "Decision",
    "DecisionService",
    "LineItem",
    "effective_bid",
    "is_eligible",
    "pacing_factor",
    "select_winner",
]
