package com.dharma.healthdevice.service;

import com.dharma.healthdevice.model.Device;
import com.dharma.healthdevice.model.TelemetryReading;
import org.springframework.stereotype.Service;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Minimal GraphQL-style field-selection endpoint for portal consumers
 * (added Dec 11, 2026 for the Abbott Software Engineer II role, whose JD
 * asks for RESTful and GraphQL APIs). This is deliberately a small subset
 * of GraphQL — one query root ({@code device} or {@code devices}), scalar
 * field selection, and one nested {@code metrics} selection — implemented
 * without a GraphQL library so the demo stays dependency-light. It is not
 * a full GraphQL server: no variables, fragments, directives or mutations.
 * Unknown fields are rejected with a GraphQL-style {@code errors} array
 * instead of being silently ignored, so a portal client learns at once
 * that it asked for something the schema does not have.
 */
@Service
public class PortalGraphQlService {

    private static final Set<String> DEVICE_FIELDS = Set.of(
            "deviceId", "name", "model", "location", "status", "readingCount", "metrics");
    private static final Set<String> METRIC_FIELDS = Set.of(
            "metric", "count", "latestValue", "unit");
    private static final Pattern DEVICE_ARG =
            Pattern.compile("device\\s*\\(\\s*id\\s*:\\s*\"([^\"]+)\"\\s*\\)");
    private static final Pattern IDENT = Pattern.compile("[A-Za-z_][A-Za-z0-9_]*");

    private final DeviceRegistry registry;
    private final TelemetryPipeline pipeline;

    public PortalGraphQlService(DeviceRegistry registry, TelemetryPipeline pipeline) {
        this.registry = registry;
        this.pipeline = pipeline;
    }

    /** Result of one query: exactly one of data / errors is populated. */
    public record GraphQlResult(Map<String, Object> data, List<String> errors) {
        public boolean ok() {
            return errors.isEmpty();
        }
    }

    public GraphQlResult execute(String query) {
        if (query == null || query.isBlank()) {
            return error("query is required");
        }
        String q = query.trim();
        if (!q.startsWith("{") || !q.endsWith("}")) {
            return error("query must be a selection set wrapped in { }");
        }
        Matcher deviceArg = DEVICE_ARG.matcher(q);
        boolean single = deviceArg.find();
        boolean list = !single && Pattern.compile("\\bdevices\\b").matcher(q).find();
        if (!single && !list) {
            return error("query root must be device(id: \"...\") or devices");
        }
        // Selected field names = every identifier except the root and the
        // argument name; order preserved, duplicates collapsed.
        Set<String> selected = new LinkedHashSet<>();
        Matcher idents = IDENT.matcher(q);
        while (idents.find()) {
            String name = idents.group();
            if (!name.equals("device") && !name.equals("devices") && !name.equals("id")) {
                selected.add(name);
            }
        }
        // The id argument value itself may contain identifiers; drop the
        // tokens that came from inside the quoted string.
        if (single) {
            Matcher argTokens = IDENT.matcher(deviceArg.group(1));
            while (argTokens.find()) {
                selected.remove(argTokens.group());
            }
        }
        Set<String> known = new LinkedHashSet<>(DEVICE_FIELDS);
        known.addAll(METRIC_FIELDS);
        for (String field : selected) {
            if (!known.contains(field)) {
                return error("unknown field: " + field);
            }
        }
        Set<String> deviceFields = new LinkedHashSet<>(selected);
        deviceFields.retainAll(DEVICE_FIELDS);
        if (deviceFields.isEmpty()) {
            return error("selection set must name at least one device field");
        }
        Set<String> metricFields = new LinkedHashSet<>(selected);
        metricFields.retainAll(METRIC_FIELDS);

        if (single) {
            String id = deviceArg.group(1);
            return registry.find(id)
                    .map(d -> new GraphQlResult(
                            Map.of("device", project(d, deviceFields, metricFields)), List.of()))
                    .orElseGet(() -> new GraphQlResult(
                            singleNull("device"),
                            List.of("no such device: " + id)));
        }
        List<Map<String, Object>> devices = new ArrayList<>();
        registry.all().stream()
                .sorted((a, b) -> a.deviceId().compareTo(b.deviceId()))
                .forEach(d -> devices.add(project(d, deviceFields, metricFields)));
        return new GraphQlResult(Map.of("devices", devices), List.of());
    }

    private Map<String, Object> project(Device d, Set<String> fields, Set<String> metricFields) {
        List<TelemetryReading> readings = pipeline.readingsFor(d.deviceId());
        Map<String, Object> out = new LinkedHashMap<>();
        for (String field : fields) {
            switch (field) {
                case "deviceId" -> out.put(field, d.deviceId());
                case "name" -> out.put(field, d.name());
                case "model" -> out.put(field, d.model());
                case "location" -> out.put(field, d.location());
                case "status" -> out.put(field, d.status());
                case "readingCount" -> out.put(field, readings.size());
                case "metrics" -> out.put(field, metricSummaries(readings, metricFields));
                default -> throw new IllegalStateException("unreachable: " + field);
            }
        }
        return out;
    }

    private List<Map<String, Object>> metricSummaries(List<TelemetryReading> readings,
                                                      Set<String> metricFields) {
        Set<String> fields = metricFields.isEmpty() ? METRIC_FIELDS : metricFields;
        Map<String, List<TelemetryReading>> byMetric = new LinkedHashMap<>();
        for (TelemetryReading r : readings) {
            byMetric.computeIfAbsent(r.metric(), k -> new ArrayList<>()).add(r);
        }
        List<Map<String, Object>> out = new ArrayList<>();
        byMetric.forEach((metric, rs) -> {
            TelemetryReading latest = rs.get(rs.size() - 1);
            Map<String, Object> row = new LinkedHashMap<>();
            for (String field : fields) {
                switch (field) {
                    case "metric" -> row.put(field, metric);
                    case "count" -> row.put(field, rs.size());
                    case "latestValue" -> row.put(field, latest.value());
                    case "unit" -> row.put(field, latest.unit());
                    default -> throw new IllegalStateException("unreachable: " + field);
                }
            }
            out.add(row);
        });
        return out;
    }

    private static Map<String, Object> singleNull(String key) {
        Map<String, Object> map = new LinkedHashMap<>();
        map.put(key, null);
        return map;
    }

    private static GraphQlResult error(String message) {
        return new GraphQlResult(Map.of(), List.of(message));
    }
}
