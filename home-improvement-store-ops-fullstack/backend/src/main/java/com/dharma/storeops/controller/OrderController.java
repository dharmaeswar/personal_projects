package com.dharma.storeops.controller;

import com.dharma.storeops.dto.CreateOrderRequest;
import com.dharma.storeops.model.OrderStatus;
import com.dharma.storeops.model.PickupOrder;
import com.dharma.storeops.service.OrderService;
import jakarta.validation.Valid;
import java.util.List;
import java.util.Map;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/orders")
public class OrderController {
    private final OrderService orders;

    public OrderController(OrderService orders) {
        this.orders = orders;
    }

    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    public PickupOrder create(@Valid @RequestBody CreateOrderRequest request) {
        return orders.create(request);
    }

    @GetMapping("/{id}")
    public PickupOrder get(@PathVariable String id) {
        return orders.get(id);
    }

    @GetMapping
    public List<PickupOrder> list(@RequestParam(required = false) String storeId,
                                  @RequestParam(required = false) String status) {
        return orders.list(storeId, status);
    }

    @PostMapping("/{id}/ready")
    public PickupOrder markReady(@PathVariable String id) {
        return orders.transition(id, OrderStatus.READY_FOR_PICKUP);
    }

    @PostMapping("/{id}/pickup")
    public PickupOrder markPickedUp(@PathVariable String id) {
        return orders.transition(id, OrderStatus.PICKED_UP);
    }

    @PostMapping("/{id}/cancel")
    public PickupOrder cancel(@PathVariable String id) {
        return orders.transition(id, OrderStatus.CANCELLED);
    }
}
