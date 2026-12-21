"""Ecommerce & subscription infrastructure (added Dec 21, 2026).

Relational (SQLite) catalog/orders/subscriptions with a REST-shaped
dispatcher and HMAC-signed, idempotent webhooks. Synthetic/local only;
not a Shopify/eBay client and no real payments move.
"""
import hashlib, hmac, json, sqlite3

class EcommerceService:
    def __init__(self, webhook_secret="demo-secret"):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.secret = webhook_secret.encode()
        self.db.executescript("""
        CREATE TABLE products(id TEXT PRIMARY KEY, name TEXT, price_cents INTEGER, stock INTEGER);
        CREATE TABLE orders(id TEXT PRIMARY KEY, buyer TEXT, total_cents INTEGER, status TEXT);
        CREATE TABLE order_items(order_id TEXT, product_id TEXT, qty INTEGER, price_cents INTEGER);
        CREATE TABLE subscriptions(id TEXT PRIMARY KEY, buyer TEXT, plan TEXT, status TEXT, renewals INTEGER);
        CREATE TABLE webhook_events(id TEXT PRIMARY KEY, kind TEXT, payload TEXT);
        """)

    def add_product(self, pid, name, price_cents, stock):
        if price_cents < 0 or stock < 0: raise ValueError("negative price/stock")
        self.db.execute("INSERT INTO products VALUES(?,?,?,?)", (pid, name, price_cents, stock))
        self.db.commit(); return {"id": pid, "name": name, "price_cents": price_cents, "stock": stock}

    def create_order(self, order_id, buyer, items):
        """items: [(product_id, qty)]; server prices, stock reserved atomically."""
        existing = self.db.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
        if existing: return dict(existing)  # idempotent replay
        total = 0
        try:
            for pid, qty in items:
                row = self.db.execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone()
                if row is None: raise ValueError(f"unknown product {pid}")
                if qty <= 0 or row["stock"] < qty: raise ValueError("insufficient stock")
                total += row["price_cents"] * qty
            for pid, qty in items:
                self.db.execute("UPDATE products SET stock=stock-? WHERE id=?", (qty, pid))
                price = self.db.execute("SELECT price_cents FROM products WHERE id=?", (pid,)).fetchone()[0]
                self.db.execute("INSERT INTO order_items VALUES(?,?,?,?)", (order_id, pid, qty, price))
            self.db.execute("INSERT INTO orders VALUES(?,?,?,?)", (order_id, buyer, total, "PLACED"))
            self.db.commit()
        except Exception:
            self.db.rollback(); raise
        return {"id": order_id, "buyer": buyer, "total_cents": total, "status": "PLACED"}

    def subscribe(self, sub_id, buyer, plan):
        self.db.execute("INSERT OR IGNORE INTO subscriptions VALUES(?,?,?,?,0)", (sub_id, buyer, plan, "ACTIVE"))
        self.db.commit()
        return dict(self.db.execute("SELECT * FROM subscriptions WHERE id=?", (sub_id,)).fetchone())

    def sign(self, payload: bytes) -> str:
        return hmac.new(self.secret, payload, hashlib.sha256).hexdigest()

    def handle_webhook(self, event_id, kind, payload: dict, signature: str):
        raw = json.dumps(payload, sort_keys=True).encode()
        if not hmac.compare_digest(self.sign(raw), signature):
            raise ValueError("bad webhook signature")
        cur = self.db.execute("INSERT OR IGNORE INTO webhook_events VALUES(?,?,?)",
                              (event_id, kind, raw.decode()))
        if cur.rowcount == 0:
            self.db.commit(); return {"status": "duplicate_ignored"}
        if kind == "subscription.renewed":
            self.db.execute("UPDATE subscriptions SET renewals=renewals+1 WHERE id=?", (payload["subscription_id"],))
        elif kind == "subscription.cancelled":
            self.db.execute("UPDATE subscriptions SET status='CANCELLED' WHERE id=?", (payload["subscription_id"],))
        self.db.commit(); return {"status": "processed"}

    def handle(self, method, path, body=None):
        """REST-shaped dispatcher: returns (status, dict)."""
        body = body or {}
        try:
            if method == "POST" and path == "/v1/products":
                return 201, self.add_product(body["id"], body["name"], body["price_cents"], body["stock"])
            if method == "GET" and path == "/v1/products":
                return 200, {"products": [dict(r) for r in self.db.execute("SELECT * FROM products ORDER BY id")]}
            if method == "POST" and path == "/v1/orders":
                return 201, self.create_order(body["id"], body["buyer"], [tuple(i) for i in body["items"]])
            if method == "POST" and path == "/v1/subscriptions":
                return 201, self.subscribe(body["id"], body["buyer"], body["plan"])
            return 404, {"error": "not found"}
        except (ValueError, KeyError) as e:
            return 400, {"error": str(e)}
