package com.dharma.banking.pharmacy;

import com.dharma.banking.dto.AdvanceOrderRequest;
import com.dharma.banking.dto.CreateDispensingOrderRequest;
import com.dharma.banking.dto.DispensingOrderResponse;
import jakarta.validation.Valid;
import java.util.List;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/dispensing-orders")
public class DispensingOrderController {
    private final DispensingOrderService service;

    public DispensingOrderController(DispensingOrderService service) {
        this.service = service;
    }

    @PostMapping
    public DispensingOrderResponse create(@Valid @RequestBody CreateDispensingOrderRequest request) {
        return service.createOrder(request);
    }

    @GetMapping("/{id}")
    public DispensingOrderResponse get(@PathVariable String id) {
        return service.getOrder(id);
    }

    @GetMapping
    public List<DispensingOrderResponse> list(@RequestParam(required = false) String status) {
        return service.listOrders(status);
    }

    @PostMapping("/{id}/advance")
    public DispensingOrderResponse advance(@PathVariable String id,
                                           @Valid @RequestBody AdvanceOrderRequest request) {
        return service.advanceOrder(id, request.getToStatus());
    }

    @GetMapping("/{id}/events")
    public List<DispensingOrderEvent> events(@PathVariable String id) {
        return service.eventsFor(id);
    }
}
