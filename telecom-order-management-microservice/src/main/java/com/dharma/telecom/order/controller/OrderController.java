package com.dharma.telecom.order.controller;

import com.dharma.telecom.order.dto.CreateOrderRequest;
import com.dharma.telecom.order.dto.OrderResponse;
import com.dharma.telecom.order.model.Order;
import com.dharma.telecom.order.service.OrderService;
import com.dharma.telecom.order.exception.BadRequestException;
import jakarta.validation.Valid;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;
import java.util.Map;

@RestController
@RequestMapping("/api/orders")
public class OrderController {

    private final OrderService orderService;

    public OrderController(OrderService orderService) {
        this.orderService = orderService;
    }

    /** Create an order (status CREATED). Replaying X-Idempotency-Key returns the original order. */
    @PostMapping
    public ResponseEntity<OrderResponse> create(
            @Valid @RequestBody CreateOrderRequest request,
            @RequestHeader(value = "X-Idempotency-Key", required = false) String idempotencyKey) {
        Order order = orderService.createOrder(request.getCustomerId(), request.getLines(), idempotencyKey);
        return ResponseEntity.status(HttpStatus.CREATED).body(OrderResponse.from(order));
    }

    /** Run the fulfilment workflow for a CREATED (or retry a FAILED) order. */
    @PostMapping("/{id}/process")
    public OrderResponse process(@PathVariable String id) {
        return OrderResponse.from(orderService.processOrder(id));
    }

    @PostMapping("/{id}/cancel")
    public OrderResponse cancel(@PathVariable String id) {
        return OrderResponse.from(orderService.cancelOrder(id));
    }

    @GetMapping("/{id}")
    public OrderResponse get(@PathVariable String id) {
        return orderService.findOrder(id)
                .map(OrderResponse::from)
                .orElseThrow(() -> new IllegalArgumentException("unknown order: " + id));
    }

    @GetMapping
    public Map<String, Object> list(
            @RequestParam(defaultValue = "0") int page,
            @RequestParam(defaultValue = "20") int size) {
        if (page < 0 || size < 1 || size > 100) {
            throw new BadRequestException("page >= 0 and 1 <= size <= 100 required");
        }
        List<OrderResponse> content = orderService.listOrders(page, size).stream()
                .map(OrderResponse::from)
                .toList();
        int total = orderService.totalOrders();
        return Map.of("content", content, "page", page, "size", size,
                "totalElements", total, "totalPages", (int) Math.ceil((double) total / size));
    }
}
