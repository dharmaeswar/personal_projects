package com.dharma.banking.model;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.UUID;

/** A shopping cart: priced items in one currency. Adding the same SKU twice merges into one line instead of duplicating it. */
public class Cart {
    private final String id;
    private final String currency;
    private final List<CartItem> items = new ArrayList<>();

    public Cart(String currency) {
        this.id = UUID.randomUUID().toString();
        this.currency = currency;
    }

    public String getId() { return id; }
    public String getCurrency() { return currency; }

    public synchronized List<CartItem> getItems() {
        return Collections.unmodifiableList(new ArrayList<>(items));
    }

    /** Adds a line, merging with an existing line for the same SKU. */
    public synchronized void addItem(CartItem item) {
        for (CartItem existing : items) {
            if (existing.getSku().equals(item.getSku())) {
                existing.addQuantity(item.getQuantity());
                return;
            }
        }
        items.add(item);
    }

    public synchronized boolean isEmpty() {
        return items.isEmpty();
    }

    /** Sum of every line total, at scale 2. */
    public synchronized BigDecimal subtotal() {
        BigDecimal total = BigDecimal.ZERO.setScale(2, RoundingMode.HALF_UP);
        for (CartItem item : items) {
            total = total.add(item.lineTotal());
        }
        return total;
    }
}
