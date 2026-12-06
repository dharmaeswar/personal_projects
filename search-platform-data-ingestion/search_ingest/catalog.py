"""Synthetic retail catalog data (seeded, deterministic).

The catalog stands in for a retailer product feed: SKU, title, brand,
category, price, stock, rating. Nothing here is real Lowe's data.
"""

import random

CATEGORIES = {
    "Tools",
    "Appliances",
    "Lumber",
    "Paint",
    "Electrical",
    "Plumbing",
    "Garden",
    "Hardware",
}

_BRANDS = ["Craftsman", "Kobalt", "DeWalt", "Bosch", "Ryobi", "Husky", "Stanley"]
_TITLES = {
    "Tools": ["Cordless Drill Kit", "Circular Saw", "Socket Wrench Set", "Hammer Drill"],
    "Appliances": ["Front Load Washer", "Refrigerator", "Dishwasher", "Electric Range"],
    "Lumber": ["Pine Stud 2x4", "Plywood Sheet", "Cedar Deck Board", "MDF Panel"],
    "Paint": ["Interior Latex Paint", "Exterior Primer", "Spray Paint", "Wood Stain"],
    "Electrical": ["LED Bulb 4-Pack", "Circuit Breaker", "Extension Cord", "Dimmer Switch"],
    "Plumbing": ["Faucet Set", "PVC Pipe 10ft", "Toilet Fill Valve", "Drain Snake"],
    "Garden": ["Gas Lawn Mower", "Garden Hose", "Patio Chair", "Fertilizer Bag"],
    "Hardware": ["Door Hinge Set", "Padlock", "Screw Assortment", "Wall Anchor Kit"],
}


def generate_catalog(n=60, seed=42):
    """Generate n synthetic catalog products, deterministic for a given seed."""
    rng = random.Random(seed)
    products = []
    categories = sorted(CATEGORIES)
    per_category = {c: 0 for c in categories}
    for i in range(n):
        category = categories[i % len(categories)]
        title = _TITLES[category][per_category[category] % len(_TITLES[category])]
        per_category[category] += 1
        products.append(
            {
                "sku": f"SKU-{1000 + i}",
                "title": f"{title} {i + 1}",
                "brand": _BRANDS[i % len(_BRANDS)],
                "category": category,
                "price": round(rng.uniform(9.99, 899.99), 2),
                "stock": rng.randint(0, 250),
                "rating": round(rng.uniform(3.0, 5.0), 1),
                "updated_at": "2026-12-04T00:00:00Z",
            }
        )
    return products


def make_batch_feed(products):
    """Build a nightly batch feed from the catalog, with bad rows planted.

    Plants 5 bad rows on purpose: a duplicate SKU, a missing price, a
    negative price, an unknown category, and a missing title. A real feed
    lands dirty the same way; the pipeline must quarantine, not crash.
    """
    feed = [dict(p) for p in products]
    feed.append(dict(products[0]))  # duplicate SKU
    feed.append(
        {"sku": "SKU-9001", "title": "Mystery Widget", "brand": "NoName",
         "category": "Tools", "stock": 5, "rating": 4.0,
         "updated_at": "2026-12-04T00:00:00Z"}  # missing price
    )
    bad_price = dict(products[1])
    bad_price["price"] = -12.50
    feed.append(bad_price)
    bad_cat = dict(products[2])
    bad_cat["category"] = "Spaceships"
    feed.append(bad_cat)
    bad_title = dict(products[3])
    bad_title["title"] = ""
    feed.append(bad_title)
    return feed


def make_event_stream(products, seed=42):
    """Build a near-real-time event stream over the catalog.

    Events: price updates, stock updates, one new product, one delete, and
    one poison event (malformed payload) that must land in the dead-letter
    queue instead of breaking the consumer.
    """
    rng = random.Random(seed)
    events = []
    for i, product in enumerate(products[:12]):
        if i % 3 == 0:
            events.append(
                {"type": "price_update", "sku": product["sku"],
                 "price": round(product["price"] * 0.9, 2),
                 "updated_at": "2026-12-04T06:00:00Z"}
            )
        elif i % 3 == 1:
            events.append(
                {"type": "stock_update", "sku": product["sku"],
                 "stock": rng.randint(0, 50),
                 "updated_at": "2026-12-04T06:00:00Z"}
            )
        else:
            events.append(
                {"type": "price_update", "sku": product["sku"],
                 "price": round(product["price"] * 1.05, 2),
                 "updated_at": "2026-12-04T06:00:00Z"}
            )
    events.append(
        {"type": "new_product",
         "product": {"sku": "SKU-2001", "title": "Smart Thermostat Pro",
                     "brand": "Honeywell", "category": "Electrical",
                     "price": 129.99, "stock": 40, "rating": 4.6,
                     "updated_at": "2026-12-04T06:00:00Z"}}
    )
    events.append({"type": "delete_product", "sku": products[5]["sku"]})
    events.append({"type": "price_update", "sku": "SKU-9999"})  # poison: no price
    return events
