# Seller Promotions Service

A full-stack service for the tools sellers on a two-sided marketplace use
to engage buyers: sale events, promo codes, and targeted offers — with
pilot releases and A/B experiments deciding what ships next. Built as a
portfolio project for Etsy's **Software Engineer II, Seller Promotions**
role (Seller Growth initiative).

**All data is synthetic and seeded.** No real Etsy seller, buyer, listing,
or promotion data is used, and nothing here is a claim about any real
company or promotion.

## Problem statement

Sellers need to run promotions that actually move their business — a
weekend sale, a thank-you code for repeat buyers, an offer for buyers who
favourited a listing but did not buy — without the maths ever going wrong
at checkout. Three things go wrong without a service like this:

- overlapping promotions stack in ways nobody can explain to a buyer;
- a code redeems after its window closed, below its minimum order, or
  past its use limit;
- a new promotion idea ships to every seller at once, with no measurement
  of whether it helped.

This service fixes that with one flow: validated promotions, a
deterministic discount engine, and pilot releases measured as experiments.

## What it does

- **Promotions** (`seller_promotions/promotions.py`) — three kinds:
  sale events, promo codes, targeted offers. Validation fails loudly with
  a reason: discount 1–90%, end after start, codes 4–16 uppercase
  letters/digits, targeted offers need an audience segment, minimum order
  and use limits enforced. Status is derived (scheduled / active / ended /
  exhausted), never stored and left to drift.
- **Discount engine** (`seller_promotions/pricing.py`) — prices an order
  in `Decimal`, rounded half-up to cents. Stacking rule a seller can
  explain: at most one sale event plus one code/offer per order; when
  promotions of the same kind overlap, the best discount wins and the
  losers are reported with a reason. A discount never exceeds the order
  total. Every rejection names its cause (expired, below minimum, code
  not entered, wrong audience).
- **Experiments** (`seller_promotions/experiments.py`) — a new promotion
  idea rolls out to a pilot percentage of sellers, split deterministically
  into control/treatment by hashing the seller id, so the same seller
  always lands in the same arm. The report gives conversion per arm,
  lift, a two-proportion z-score, and a sample-ratio-mismatch check, with
  a SHIP / HOLD / INCONCLUSIVE verdict that refuses a result bought with
  a skewed split.
- **Service layer** (`seller_promotions/service.py`) — in-memory store with
  an append-only event log (promotion created, code redeemed, exposure,
  conversion) so a seller's promotion history can be replayed and
  audited. Duplicate promotion ids and duplicate codes per seller are
  rejected.
- **API + dashboard** (`seller_promotions/api.py`) — a standard-library
  HTTP API (`/v1/promotions`, `/v1/redeem`, `/v1/experiments/...`) and a
  plain HTML/JavaScript seller dashboard at `/` for creating a promotion
  and pricing an order — no build step, no framework.

## Demo

```bash
python -m pytest tests -q          # 37 tests
python -m seller_promotions       # seeded demo as JSON
python -m seller_promotions serve # API + dashboard on http://localhost:8000
```

Seeded demo result:

- Promotions created for `shop-maple`: 20% weekend sale, `THANKYOU10`
  (10% off, $25 minimum, 100 uses), 15% targeted offer for buyers who
  favourited a listing.
- A $60 order from a repeat buyer with the code: $12.00 sale + $6.00 code
  = $18.00 off, final total $42.00.
- A $20 order with the code: only the 20% sale applies ($4.00 off) — the
  code is rejected with its reason, below the $25 minimum.
- Pilot experiment `exp-offer-timing` (40% rollout, 200 sellers):
  78 enrolled, treatment converts 24.3% vs control 14.6% (lift +9.7pp,
  z = 1.08) — INCONCLUSIVE at this sample size, so the pilot keeps
  running instead of shipping on a noisy read.

## Honest limits

- The store is in-memory: restart the service and the promotions are
  gone. The service layer is written so a real store can replace the
  dicts without changing the API.
- Front-end is a plain HTML/JavaScript dashboard, not TypeScript/React —
  the JD's front-end stack is a gap in my record, and this project does
  not pretend otherwise. The API contract it exercises (create promotion,
  price order, enroll/convert/report) is the same contract a React client
  would call.
- No PHP/MySQL/Memcached: the back end is Python + standard library,
  matching the JD's "any modern language" wording for the 2+ years
  requirement.
