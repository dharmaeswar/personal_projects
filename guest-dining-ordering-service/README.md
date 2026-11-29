# Guest Dining Ordering Service

A portfolio project for a **Software Engineer II, Consumer** role (Toast-style
guest-facing digital dining). It builds the guest side of a restaurant ordering
product: browse restaurant menus, build a cart, place an order, and track its
status — backend service, REST API, and web client, end to end.

**All data is synthetic and seeded.** No real restaurant, menu, or guest data
is used, and nothing here describes a real restaurant system or a production
service.

## Problem statement

A guest opens a dining app, picks a restaurant, browses its menu, adds items
to a cart, checks out, and watches the order move from placed to delivered.
The service has to price the cart correctly (integer cents, flat tax), refuse
bad input (unknown items, unavailable items, empty carts, impossible status
moves), and give the web, iOS, and Android clients one consistent REST API.

## What it does

| Module | Consumer-team duty it maps to |
|---|---|
| `dining/menu.py` | **Menu catalog** — restaurants and menu items with prices in integer cents, availability flags, dietary tags |
| `dining/store.py` | **Document store** — in-memory NoSQL-style collections (carts, orders) standing in for DynamoDB; see limits below |
| `dining/orders.py` | **Cart + order lifecycle** — cart per restaurant, pricing with 8.75% tax, order placement, fixed status flow PLACED → CONFIRMED → PREPARING → READY → DELIVERED, cancel only before READY |
| `dining/server.py` | **REST API + web client** — `GET /api/restaurants`, `GET /api/restaurants/<id>/menu`, carts, items, orders, order status; `GET /` serves the guest web UI; JSON errors (400 bad input, 404 unknown id) |
| `static/index.html` | **Guest web UI** — browse restaurants and menus, add to cart, place an order, refresh order status; plain HTML/JS calling the same REST API a mobile client would use |
| `run_demo.py` | **Demo** — seeds a cart, prices it, places an order, walks it to DELIVERED |

## Run it

```bash
python3 run_demo.py
python3 -m dining.server 8080   # then open http://127.0.0.1:8080/
python3 -m pytest tests/ -q
```

## Tests

`python3 -m pytest tests/ -q` — **23 tests pass**: menu catalog (5), cart
pricing and order lifecycle (12), and the live HTTP API end to end (6),
including the full guest flow (create cart → add items → price → place order →
advance status → fetch order) and the error paths (404 unknown ids, 400 bad
quantities, empty carts, skipped statuses).

## Honest limits

- **Standard library only** (Python 3.12, pytest for tests). No React,
  TypeScript, Swift, Kotlin, GraphQL, or real DynamoDB is used here — those
  are JD-adjacent skills, not claimed from this project. The web UI is plain
  HTML/JavaScript, not React; there are no iOS or Android clients.
- The document store is **in-memory and single-process**: it models the
  shape of a NoSQL store, it is not DynamoDB and it does not persist.
- Prices use a flat 8.75% tax and integer cents; there is no payment
  processing, no real restaurant data, and no user accounts.
