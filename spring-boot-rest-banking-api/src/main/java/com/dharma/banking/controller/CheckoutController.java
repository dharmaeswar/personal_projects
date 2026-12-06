package com.dharma.banking.controller;

import com.dharma.banking.dto.AddCartItemRequest;
import com.dharma.banking.dto.CartResponse;
import com.dharma.banking.dto.CheckoutRequest;
import com.dharma.banking.dto.OrderResponse;
import com.dharma.banking.service.CheckoutService;
import jakarta.validation.Valid;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api")
public class CheckoutController {
    private final CheckoutService service;

    public CheckoutController(CheckoutService service) {
        this.service = service;
    }

    @PostMapping("/carts")
    public CartResponse createCart(@RequestBody(required = false) java.util.Map<String, String> body) {
        String currency = body != null && body.get("currency") != null ? body.get("currency") : "USD";
        return service.createCart(currency);
    }

    @PostMapping("/carts/{id}/items")
    public CartResponse addItem(@PathVariable String id,
            @Valid @RequestBody AddCartItemRequest request) {
        return service.addItem(id, request);
    }

    @GetMapping("/carts/{id}")
    public CartResponse getCart(@PathVariable String id) {
        return service.getCart(id);
    }

    @PostMapping("/checkout")
    public OrderResponse checkout(@Valid @RequestBody CheckoutRequest request) {
        return service.checkout(request);
    }

    @PostMapping("/checkout/{id}/capture")
    public OrderResponse capture(@PathVariable String id) {
        return service.captureOrder(id);
    }

    @GetMapping("/checkout/{id}")
    public OrderResponse getOrder(@PathVariable String id) {
        return service.getOrder(id);
    }
}
