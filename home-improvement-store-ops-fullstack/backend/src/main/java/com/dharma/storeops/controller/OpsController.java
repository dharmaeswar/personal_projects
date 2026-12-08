package com.dharma.storeops.controller;

import com.dharma.storeops.model.DomainEvent;
import com.dharma.storeops.repository.EventLog;
import com.dharma.storeops.repository.InventoryRepository;
import com.dharma.storeops.repository.OrderRepository;
import com.dharma.storeops.repository.ProductRepository;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api")
public class OpsController {
    private final EventLog events;
    private final ProductRepository products;
    private final OrderRepository orders;
    private final InventoryRepository inventory;

    public OpsController(EventLog events, ProductRepository products,
                         OrderRepository orders, InventoryRepository inventory) {
        this.events = events;
        this.products = products;
        this.orders = orders;
        this.inventory = inventory;
    }

    @GetMapping("/events")
    public List<DomainEvent> events(@RequestParam(required = false) String type) {
        if (type == null || type.isBlank()) {
            return events.findAll();
        }
        return events.findByType(type);
    }

    @GetMapping("/health")
    public Map<String, String> health() {
        return Map.of("status", "UP", "service", "home-improvement-store-ops");
    }

    @GetMapping("/metrics")
    public Map<String, Object> metrics() {
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("products", products.findAll().size());
        out.put("orders", orders.findAll().size());
        Map<String, Integer> byStatus = new LinkedHashMap<>();
        for (var order : orders.findAll()) {
            byStatus.merge(order.getStatus().name(), 1, Integer::sum);
        }
        out.put("ordersByStatus", byStatus);
        out.put("events", events.findAll().size());
        out.put("inventoryRowsStore3505", inventory.findByStore("3505").size());
        return out;
    }
}
