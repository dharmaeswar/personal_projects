package com.dharmaeswar.connectors;

import java.util.HashMap;
import java.util.Map;
import java.util.Set;

/** String key/value settings a connector is built from. */
public final class ConnectorConfig {

    private final Map<String, String> values;

    public ConnectorConfig(Map<String, String> values) {
        this.values = new HashMap<>(values);
    }

    public static ConnectorConfig of(String... keyValuePairs) {
        if (keyValuePairs.length % 2 != 0) {
            throw new IllegalArgumentException("key/value pairs must be even");
        }
        Map<String, String> values = new HashMap<>();
        for (int i = 0; i < keyValuePairs.length; i += 2) {
            values.put(keyValuePairs[i], keyValuePairs[i + 1]);
        }
        return new ConnectorConfig(values);
    }

    /** Required setting; throws if missing or blank. */
    public String require(String key) {
        String v = values.get(key);
        if (v == null || v.isBlank()) {
            throw new IllegalArgumentException("missing required config: " + key);
        }
        return v;
    }

    public String optional(String key, String defaultValue) {
        String v = values.get(key);
        return (v == null || v.isBlank()) ? defaultValue : v;
    }

    public int getInt(String key, int defaultValue) {
        String v = values.get(key);
        if (v == null || v.isBlank()) {
            return defaultValue;
        }
        try {
            return Integer.parseInt(v.trim());
        } catch (NumberFormatException e) {
            throw new IllegalArgumentException("config " + key + " is not an integer: " + v);
        }
    }

    public Set<String> keys() {
        return Set.copyOf(values.keySet());
    }
}
