package com.dharma.telecom.order.service;

import org.springframework.stereotype.Component;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CopyOnWriteArrayList;

/** In-memory per-operation latency recorder: p50/p95/count, the numbers the
 *  performance-optimization work in the JD is measured with. */
@Component
public class LatencyRecorder {

    private final Map<String, List<Long>> samples = new ConcurrentHashMap<>();

    public void record(String operation, long millis) {
        samples.computeIfAbsent(operation, k -> new CopyOnWriteArrayList<>()).add(millis);
    }

    public Map<String, Object> summary(String operation) {
        List<Long> values = new ArrayList<>(samples.getOrDefault(operation, List.of()));
        Collections.sort(values);
        if (values.isEmpty()) {
            return Map.of("operation", operation, "count", 0);
        }
        return Map.of(
                "operation", operation,
                "count", values.size(),
                "p50_ms", percentile(values, 50),
                "p95_ms", percentile(values, 95),
                "max_ms", values.get(values.size() - 1));
    }

    public Map<String, Object> allSummaries() {
        return samples.keySet().stream()
                .collect(java.util.stream.Collectors.toMap(k -> k, this::summary));
    }

    private static long percentile(List<Long> sorted, int p) {
        int index = (int) Math.ceil(p / 100.0 * sorted.size()) - 1;
        return sorted.get(Math.max(0, index));
    }
}
