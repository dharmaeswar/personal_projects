package com.dharma.healthdevice.controller;

import com.dharma.healthdevice.service.PortalGraphQlService;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.LinkedHashMap;
import java.util.Map;

/**
 * GraphQL-style query endpoint for portal consumers:
 * {@code POST /api/v1/graphql} with {@code {"query": "{ device(id: \"PUMP-01\") { name readingCount } }"}}.
 * Responses follow the GraphQL envelope ({@code data} / {@code errors});
 * a malformed query or unknown field is HTTP 400, an unknown device id is
 * HTTP 200 with {@code data.device} null plus an error entry.
 */
@RestController
@RequestMapping("/api/v1/graphql")
public class GraphQlController {

    private final PortalGraphQlService graphQl;

    public GraphQlController(PortalGraphQlService graphQl) {
        this.graphQl = graphQl;
    }

    @PostMapping
    public ResponseEntity<Map<String, Object>> query(@RequestBody Map<String, String> body) {
        PortalGraphQlService.GraphQlResult result =
                graphQl.execute(body == null ? null : body.get("query"));
        Map<String, Object> envelope = new LinkedHashMap<>();
        if (!result.data().isEmpty()) {
            envelope.put("data", result.data());
        }
        if (!result.errors().isEmpty()) {
            envelope.put("errors", result.errors().stream()
                    .map(m -> Map.of("message", m)).toList());
        }
        // Unknown-device keeps data (null device) -> 200; pure errors -> 400.
        boolean badRequest = result.data().isEmpty() && !result.errors().isEmpty();
        return badRequest ? ResponseEntity.badRequest().body(envelope)
                : ResponseEntity.ok(envelope);
    }
}
