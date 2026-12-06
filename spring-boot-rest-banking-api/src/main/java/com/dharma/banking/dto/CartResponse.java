package com.dharma.banking.dto;

import com.dharma.banking.model.Cart;
import com.dharma.banking.model.CartItem;
import java.math.BigDecimal;
import java.util.List;

public class CartResponse {
    private final String id;
    private final String currency;
    private final List<CartItem> items;
    private final BigDecimal subtotal;

    public CartResponse(Cart cart) {
        this.id = cart.getId();
        this.currency = cart.getCurrency();
        this.items = cart.getItems();
        this.subtotal = cart.subtotal();
    }

    public String getId() { return id; }
    public String getCurrency() { return currency; }
    public List<CartItem> getItems() { return items; }
    public BigDecimal getSubtotal() { return subtotal; }
}
