package com.dharma.banking.commerce;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicLong;

/**
 * Synthetic commerce products/pricing/inventory microservice core (Disney SWE
 * 10167221 update). Models a scalable web-service slice: catalog lookup,
 * price quotes with tax, inventory reservation/release with idempotency,
 * and run-quality metrics for production monitoring. In-memory only;
 * no MongoDB, GraphQL, Splunk, AppDynamics, OTEL or Grafana is claimed.
 */
public class CommerceCatalogService {
    public record Product(String sku, String name, BigDecimal price, int inventory) {}
    public record Quote(String sku, int quantity, BigDecimal unitPrice, BigDecimal subtotal,
                        BigDecimal tax, BigDecimal total) {}
    public record Reservation(String id, String sku, int quantity, String status) {}

    private final Map<String, Product> products = new ConcurrentHashMap<>();
    private final Map<String, Reservation> reservations = new ConcurrentHashMap<>();
    private final Map<String, String> idempotency = new ConcurrentHashMap<>();
    private final AtomicLong seq = new AtomicLong();
    private final AtomicLong quotes = new AtomicLong();
    private final AtomicLong rejected = new AtomicLong();

    public synchronized Product addProduct(String sku, String name, BigDecimal price, int inventory) {
        if (sku == null || sku.isBlank() || price == null || price.signum() < 0 || inventory < 0)
            throw new IllegalArgumentException("invalid product");
        Product p = new Product(sku, name, price.setScale(2, RoundingMode.HALF_UP), inventory);
        products.put(sku, p);
        return p;
    }

    public Product get(String sku) {
        Product p = products.get(sku);
        if (p == null) throw new IllegalArgumentException("unknown sku: " + sku);
        return p;
    }

    public List<Product> listAvailable() {
        List<Product> out = new ArrayList<>();
        for (Product p : products.values()) if (p.inventory() > 0) out.add(p);
        out.sort((a, b) -> a.sku().compareTo(b.sku()));
        return out;
    }

    public Quote quote(String sku, int quantity, BigDecimal taxRate) {
        if (quantity <= 0 || taxRate == null || taxRate.signum() < 0)
            throw new IllegalArgumentException("invalid quote");
        Product p = get(sku);
        BigDecimal subtotal = p.price().multiply(BigDecimal.valueOf(quantity))
                .setScale(2, RoundingMode.HALF_UP);
        BigDecimal tax = subtotal.multiply(taxRate).setScale(2, RoundingMode.HALF_UP);
        quotes.incrementAndGet();
        return new Quote(sku, quantity, p.price(), subtotal, tax, subtotal.add(tax));
    }

    public synchronized Reservation reserve(String sku, int quantity, String idempotencyKey) {
        if (idempotencyKey != null && idempotency.containsKey(idempotencyKey))
            return reservations.get(idempotency.get(idempotencyKey));
        if (quantity <= 0) throw new IllegalArgumentException("quantity must be positive");
        Product p = get(sku);
        if (p.inventory() < quantity) {
            rejected.incrementAndGet();
            throw new IllegalStateException("insufficient inventory for " + sku);
        }
        products.put(sku, new Product(sku, p.name(), p.price(), p.inventory() - quantity));
        Reservation r = new Reservation("RES-" + seq.incrementAndGet(), sku, quantity, "RESERVED");
        reservations.put(r.id(), r);
        if (idempotencyKey != null) idempotency.put(idempotencyKey, r.id());
        return r;
    }

    public synchronized Reservation release(String reservationId) {
        Reservation r = reservations.get(reservationId);
        if (r == null) throw new IllegalArgumentException("unknown reservation");
        if ("RELEASED".equals(r.status())) return r;
        Product p = get(r.sku());
        products.put(r.sku(), new Product(r.sku(), p.name(), p.price(), p.inventory() + r.quantity()));
        Reservation released = new Reservation(r.id(), r.sku(), r.quantity(), "RELEASED");
        reservations.put(r.id(), released);
        return released;
    }

    /** Run-quality metrics a monitor would scrape (counts only, no vendor tool claimed). */
    public Map<String, Long> metrics() {
        Map<String, Long> m = new LinkedHashMap<>();
        m.put("products", (long) products.size());
        m.put("quotes", quotes.get());
        m.put("reservations", (long) reservations.size());
        m.put("rejectedReservations", rejected.get());
        return m;
    }
}
