"""Menu catalog for the guest dining service.

Synthetic data only: two invented restaurants with seeded menus. Prices are
stored in integer cents so totals never suffer float rounding. Nothing here
describes a real restaurant or real menu.
"""

RESTAURANTS = [
    {
        "id": "rest-1",
        "name": "Maple & Main Kitchen",
        "cuisine": "American",
        "rating": 4.6,
        "delivery_minutes": 25,
    },
    {
        "id": "rest-2",
        "name": "Saffron Corner",
        "cuisine": "Indian",
        "rating": 4.8,
        "delivery_minutes": 35,
    },
]

MENU_ITEMS = {
    "rest-1": [
        {"id": "m1", "name": "Smash Burger", "description": "Double patty, cheddar, pickles, house sauce",
         "price_cents": 1495, "category": "Mains", "tags": [], "available": True},
        {"id": "m2", "name": "Truffle Fries", "description": "Parmesan, truffle oil, chives",
         "price_cents": 695, "category": "Sides", "tags": ["vegetarian"], "available": True},
        {"id": "m3", "name": "Garden Salad", "description": "Greens, tomato, cucumber, lemon vinaigrette",
         "price_cents": 995, "category": "Mains", "tags": ["vegetarian", "gluten-free"], "available": True},
        {"id": "m4", "name": "Buffalo Wings", "description": "Eight wings, blue cheese dip",
         "price_cents": 1295, "category": "Mains", "tags": [], "available": True},
        {"id": "m5", "name": "Chocolate Brownie", "description": "Warm brownie, vanilla ice cream",
         "price_cents": 795, "category": "Desserts", "tags": ["vegetarian"], "available": True},
        {"id": "m6", "name": "Lemonade", "description": "Fresh-squeezed, lightly sweetened",
         "price_cents": 395, "category": "Drinks", "tags": ["vegetarian", "gluten-free"], "available": False},
    ],
    "rest-2": [
        {"id": "s1", "name": "Butter Chicken", "description": "Tomato-cream sauce, fenugreek, basmati rice",
         "price_cents": 1695, "category": "Mains", "tags": ["gluten-free"], "available": True},
        {"id": "s2", "name": "Paneer Tikka", "description": "Charred paneer, peppers, mint chutney",
         "price_cents": 1395, "category": "Mains", "tags": ["vegetarian", "gluten-free"], "available": True},
        {"id": "s3", "name": "Garlic Naan", "description": "Tandoor-baked, garlic butter",
         "price_cents": 495, "category": "Sides", "tags": ["vegetarian"], "available": True},
        {"id": "s4", "name": "Vegetable Biryani", "description": "Saffron rice, seasonal vegetables, raita",
         "price_cents": 1495, "category": "Mains", "tags": ["vegetarian"], "available": True},
        {"id": "s5", "name": "Mango Lassi", "description": "Yogurt, mango, cardamom",
         "price_cents": 595, "category": "Drinks", "tags": ["vegetarian", "gluten-free"], "available": True},
        {"id": "s6", "name": "Gulab Jamun", "description": "Two pieces, rose syrup",
         "price_cents": 695, "category": "Desserts", "tags": ["vegetarian"], "available": True},
    ],
}


def list_restaurants():
    """Return copies of every restaurant in the catalog."""
    return [dict(r) for r in RESTAURANTS]


def get_restaurant(restaurant_id):
    """Return one restaurant by id, or None."""
    for restaurant in RESTAURANTS:
        if restaurant["id"] == restaurant_id:
            return dict(restaurant)
    return None


def get_menu(restaurant_id):
    """Return the menu items for a restaurant, or None when unknown."""
    items = MENU_ITEMS.get(restaurant_id)
    if items is None:
        return None
    return [dict(item) for item in items]


def get_item(restaurant_id, item_id):
    """Return one menu item by id, or None."""
    for item in MENU_ITEMS.get(restaurant_id, []):
        if item["id"] == item_id:
            return dict(item)
    return None
