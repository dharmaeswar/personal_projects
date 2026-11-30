package com.dharmaeswar.connectors;

import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Objects;

/** One row flowing through a connector: a {@link Schema} plus typed values. */
public final class Record {

    private final Schema schema;
    private final Map<String, Object> values = new LinkedHashMap<>();

    public Record(Schema schema, Map<String, Object> values) {
        this.schema = Objects.requireNonNull(schema, "schema");
        for (Map.Entry<String, Object> e : values.entrySet()) {
            Field f = schema.field(e.getKey());
            if (!f.accepts(e.getValue())) {
                throw new IllegalArgumentException(
                        "value for " + e.getKey() + " is not a " + f.type());
            }
            this.values.put(e.getKey(), e.getValue());
        }
    }

    public static Record of(Schema schema, Object... nameValuePairs) {
        if (nameValuePairs.length % 2 != 0) {
            throw new IllegalArgumentException("name/value pairs must be even");
        }
        Map<String, Object> values = new LinkedHashMap<>();
        for (int i = 0; i < nameValuePairs.length; i += 2) {
            values.put((String) nameValuePairs[i], nameValuePairs[i + 1]);
        }
        return new Record(schema, values);
    }

    public Schema schema() {
        return schema;
    }

    public Object get(String name) {
        schema.field(name); // validates the name exists
        return values.get(name);
    }

    public String getString(String name) {
        return (String) get(name);
    }

    public long getLong(String name) {
        Object v = get(name);
        return v == null ? 0L : ((Number) v).longValue();
    }

    public double getDouble(String name) {
        Object v = get(name);
        return v == null ? 0.0 : ((Number) v).doubleValue();
    }

    public Map<String, Object> values() {
        return Map.copyOf(values);
    }

    @Override
    public String toString() {
        return "Record" + values;
    }
}
