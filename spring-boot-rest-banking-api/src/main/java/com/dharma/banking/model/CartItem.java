package com.dharma.banking.model;

import java.math.BigDecimal;
import java.math.RoundingMode;

/** One line in a cart: a product, its unit price, and how many of it. Money is always BigDecimal, scale 2 — never double. */
public class CartItem {
    private final String sku;
    private final String name;
    private final BigDecimal unitPrice;
    private int quantity;

    public CartItem(String sku, String name, BigDecimal unitPrice, int quantity) {
        this.sku = sku;
        this.name = name;
        this.unitPrice = unitPrice.setScale(2, RoundingMode.HALF_UP);
        this.quantity = quantity;
    }

    public String getSku() { return sku; }
    public String getName() { return name; }
    public BigDecimal getUnitPrice() { return unitPrice; }
    public int getQuantity() { return quantity; }

    public void addQuantity(int more) {
        this.quantity += more;
    }

    /** Unit price times quantity, at scale 2. */
    public BigDecimal lineTotal() {
        return unitPrice.multiply(BigDecimal.valueOf(quantity))
                .setScale(2, RoundingMode.HALF_UP);
    }
}
