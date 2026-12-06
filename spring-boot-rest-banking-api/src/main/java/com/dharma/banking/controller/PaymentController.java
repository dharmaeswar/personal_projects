package com.dharma.banking.controller;

import com.dharma.banking.dto.AuthorizePaymentRequest;
import com.dharma.banking.dto.PaymentResponse;
import com.dharma.banking.model.PaymentEvent;
import com.dharma.banking.service.PaymentService;
import jakarta.validation.Valid;
import java.util.List;
import java.util.Map;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/payments")
public class PaymentController {
    private final PaymentService service;

    public PaymentController(PaymentService service) {
        this.service = service;
    }

    @PostMapping("/authorize")
    public PaymentResponse authorize(@Valid @RequestBody AuthorizePaymentRequest request) {
        return service.authorize(request);
    }

    @PostMapping("/{id}/capture")
    public PaymentResponse capture(@PathVariable String id) {
        return service.capture(id);
    }

    @PostMapping("/{id}/void")
    public PaymentResponse voidPayment(@PathVariable String id) {
        return service.voidPayment(id);
    }

    @GetMapping("/{id}")
    public PaymentResponse get(@PathVariable String id) {
        return service.getPayment(id);
    }

    @GetMapping("/events")
    public List<PaymentEvent> events() {
        return service.listEvents();
    }

    @GetMapping("/{id}/events")
    public List<PaymentEvent> eventsForPayment(@PathVariable String id) {
        return service.eventsForPayment(id);
    }

    @GetMapping("/switch/metrics")
    public Map<String, Map<String, Integer>> switchMetrics() {
        return service.switchMetrics();
    }
}
