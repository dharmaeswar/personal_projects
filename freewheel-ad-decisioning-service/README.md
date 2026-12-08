# FreeWheel-Style Ad Decisioning Service

A small, dependency-free Python service that picks which ad to serve for
a premium-video ad opportunity — the core decisioning step of an ad
platform like FreeWheel. For each request it checks targeting (device,
genre, geo, daypart, frequency cap), paces budgets against the elapsed
day, and runs a highest-effective-bid auction, then logs every decision
to an append-only JSONL file.

**All campaigns, viewers, and requests are synthetic and seeded
(seed 42).** Nothing here describes a real advertiser, campaign, or
audience, and nothing here is affiliated with FreeWheel or Comcast.
Built as a portfolio project for a Software Engineer 2 (FreeWheel)
application.

## What it does

- **Targeting** (`ad_decisioning/targeting.py`) — a line item is eligible
  only when device, genre, and geo all match, the request hour falls in
  its daypart (overnight windows wrap midnight), its daily budget is not
  exhausted, and the viewer is under its frequency cap. Every rejection
  names its reason, so an unfilled request is diagnosable, not silent.
- **Budget pacing** (`ad_decisioning/pacing.py`) — a line item ahead of
  its fair share of the day has its bid scaled down (floor 0.05), so
  cheaper on-pace items win instead of one buyer draining its budget
  by mid-morning. On-pace or behind-pace items bid at full strength.
- **Auction** (`ad_decisioning/auction.py`) — the winner is the eligible
  line item with the highest effective bid (`cpm_bid * pacing_factor`).
  Ties break on the lowest line item id, so the same request against
  the same state always picks the same winner.
- **Decision service** (`ad_decisioning/service.py`) — owns the line
  items, per-user impression counts, and the decision log. Each
  `decide()` call serves the winner and books its cost (`CPM / 1000`)
  or records the unfilled request with its rejection reason. `summary()`
  reports requests, fill rate, spend, wins per campaign, and spend per
  line item.

## Project structure

```text
freewheel-ad-decisioning-service/
├── ad_decisioning/
│   ├── __init__.py
│   ├── models.py       # Campaign line items, requests, decisions
│   ├── targeting.py    # eligibility checks with named rejection reasons
│   ├── pacing.py       # fair-share budget pacing factor
│   ├── auction.py      # highest-effective-bid winner selection
│   └── service.py      # stateful decisions, JSONL log, summary
├── tests/              # pytest suite (targeting, pacing, auction, service)
├── run_demo.py         # seeded demo: 200 requests, 3 campaigns
├── ARCHITECTURE.md     # design notes and deployment sketch
└── requirements.txt    # pytest only; the service itself is stdlib-only
```

## Running it

```bash
pip install -r requirements.txt
python -m pytest tests/ -q
python run_demo.py
```

## Seeded demo results (Dec 8, 2026)

200 synthetic requests across CTV, mobile, and desktop; 3 campaigns,
6 seeded line-item constraints, seed 42:

- Requests: 200 — filled 91, unfilled 109, **fill rate 45.5%**
- Spend: **$1.82** total
- Wins by campaign: Retail 68, Travel 17, Auto 6
- Spend by line item: LI-RETAIL-1 $1.224, LI-TRAVEL-1 $0.408, LI-AUTO-1 $0.192
- Unfilled requests are mostly daypart and genre misses (the Auto line
  item only serves CTV sports/news 5–11pm; Travel only serves drama/kids
  after 6pm), plus frequency-cap rejections on repeat viewers.

## Tests

**26 pytest tests pass** — targeting (device/genre/geo/daypart/cap/budget),
pacing (on-pace, ahead-of-pace, exhausted, floor), auction (highest bid,
pacing flipping the winner, no eligible item, tie-break), and service
(spend booking, cap enforcement per user, JSONL log, summary math).

## Limits, stated plainly

- In-memory state only: restart the process and budgets, counts, and
  the log start over. A production service would persist state and
  serve from a store, not from process memory.
- Pacing is a simple fair-share factor on one day; it does not model
  intraday demand curves or multi-day flight pacing.
- The auction is first-price on effective CPM with no reserve price,
  no second-price logic, and no real-time bidding exchange.
- Python only, standard library only. The FreeWheel posting also lists
  Go; Go is not a verified skill here and no Go code is claimed.

## License

MIT
