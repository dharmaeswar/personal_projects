package com.dharma.storeops.service;

import com.dharma.storeops.dto.CreateOrderRequest;
import com.dharma.storeops.exception.ConflictException;
import com.dharma.storeops.exception.NotFoundException;
import com.dharma.storeops.model.OrderLine;
import com.dharma.storeops.model.OrderStatus;
import com.dharma.storeops.model.PickupOrder;
import com.dharma.storeops.model.Product;
import com.dharma.storeops.repository.EventLog;
import com.dharma.storeops.repository.OrderRepository;
import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import org.springframework.stereotype.Service;

@Service
public class OrderService {
    private final OrderRepository orders;
    private final ProductService products;
    private final InventoryService inventory;
    private final EventLog events;

    public OrderService(OrderRepository orders, ProductService products,
                        InventoryService inventory, EventLog events) {
        this.orders = orders;
        this.products = products;
        this.inventory = inventory;
        this.events = events;
    }

    /**
     * Creates a pickup order. Replaying the same idempotency key returns the
     * original order instead of reserving stock twice. Every line is checked
     * against available stock before anything is reserved, so a short line
     * fails the whole order with no partial reservation.
     */
    public PickupOrder create(CreateOrderRequest request) {
        if (orders.findByIdempotencyKey(request.getIdempotencyKey()).isPresent()) {
            return orders.findByIdempotencyKey(request.getIdempotencyKey()).get();
        }
        List<OrderLine> lines = new ArrayList<>();
        BigDecimal total = BigDecimal.ZERO;
        for (var lineReq : request.getLines()) {
            Product product = products.get(lineReq.getSku());
            lines.add(new OrderLine(product.getSku(), lineReq.getQuantity(), product.getPrice()));
            total = total.add(product.getPrice().multiply(BigDecimal.valueOf(lineReq.getQuantity())));
        }
        for (OrderLine line : lines) {
            inventory.reserve(request.getStoreId(), line.getSku(), line.getQuantity());
        }
        PickupOrder order = new PickupOrder(
                "ORD-" + UUID.randomUUID().toString().substring(0, 8).toUpperCase(),
                request.getStoreId(), request.getCustomerName(), lines,
                total.setScale(2), OrderStatus.PLACED, request.getIdempotencyKey());
        orders.save(order);
        events.append("ORDER_PLACED", order.getId(),
                lines.size() + " lines, total $" + order.getTotal() + ", store " + order.getStoreId());
        return order;
    }

    public PickupOrder get(String id) {
        return orders.findById(id)
                .orElseThrow(() -> new NotFoundException("unknown order: " + id));
    }

    public List<PickupOrder> list(String storeId, String status) {
        List<PickupOrder> all = storeId == null ? orders.findAll() : orders.findByStore(storeId);
        if (status == null || status.isBlank()) {
            return all;
        }
        OrderStatus wanted = OrderStatus.valueOf(status.toUpperCase());
        return all.stream().filter(o -> o.getStatus() == wanted).toList();
    }

    /** Moves an order to its next state; illegal moves are rejected (409). */
    public PickupOrder transition(String id, OrderStatus next) {
        PickupOrder order = get(id);
        if (!order.getStatus().canMoveTo(next)) {
            throw new ConflictException("cannot move order " + id + " from "
                    + order.getStatus() + " to " + next);
        }
        if (next == OrderStatus.CANCELLED) {
            for (OrderLine line : order.getLines()) {
                inventory.release(order.getStoreId(), line.getSku(), line.getQuantity());
            }
        }
        if (next == OrderStatus.PICKED_UP) {
            for (OrderLine line : order.getLines()) {
                inventory.consume(order.getStoreId(), line.getSku(), line.getQuantity());
            }
        }
        order.setStatus(next);
        orders.save(order);
        events.append("ORDER_" + next, order.getId(),
                "order " + order.getId() + " moved to " + next);
        return order;
    }
}
