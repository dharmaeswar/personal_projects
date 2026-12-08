package com.dharma.telecom.order.controller;

import com.dharma.telecom.order.dto.ResolveIncidentRequest;
import com.dharma.telecom.order.model.Incident;
import com.dharma.telecom.order.service.CatalogCache;
import com.dharma.telecom.order.service.CircuitBreaker;
import com.dharma.telecom.order.service.LatencyRecorder;
import com.dharma.telecom.order.service.TriageService;
import jakarta.validation.Valid;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;
import java.util.Map;

/** Operations endpoints: defect triage queue, cache and breaker health, latency. */
@RestController
public class OpsController {

    private final TriageService triageService;
    private final CatalogCache catalogCache;
    private final CircuitBreaker circuitBreaker;
    private final LatencyRecorder latencyRecorder;

    public OpsController(TriageService triageService, CatalogCache catalogCache,
                         CircuitBreaker circuitBreaker, LatencyRecorder latencyRecorder) {
        this.triageService = triageService;
        this.catalogCache = catalogCache;
        this.circuitBreaker = circuitBreaker;
        this.latencyRecorder = latencyRecorder;
    }

    /** Open triage queue, P1 first, then oldest first. */
    @GetMapping("/api/triage")
    public List<Incident> openQueue() {
        return triageService.openQueue();
    }

    @GetMapping("/api/orders/{id}/incidents")
    public List<Incident> incidentsForOrder(@PathVariable String id) {
        return triageService.incidentsForOrder(id);
    }

    @PostMapping("/api/triage/{id}/resolve")
    public Incident resolve(@PathVariable String id, @Valid @RequestBody ResolveIncidentRequest request) {
        return triageService.resolve(id, request.getNote())
                .orElseThrow(() -> new IllegalArgumentException("unknown incident: " + id));
    }

    @GetMapping("/api/triage/patterns")
    public Map<String, Object> patterns() {
        return Map.of("openCountsByType", triageService.openCountsByType());
    }

    @GetMapping("/ops/health")
    public Map<String, String> health() {
        return Map.of("status", "UP", "circuitBreaker", circuitBreaker.getState().name());
    }

    @GetMapping("/ops/cache")
    public Map<String, Object> cache() {
        return Map.of("hits", catalogCache.getHits(), "misses", catalogCache.getMisses(),
                "hitRatio", catalogCache.hitRatio());
    }

    @GetMapping("/ops/metrics/latency")
    public Map<String, Object> latency() {
        return latencyRecorder.allSummaries();
    }
}
