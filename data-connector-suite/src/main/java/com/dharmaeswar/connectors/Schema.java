package com.dharmaeswar.connectors;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** Ordered, duplicate-free set of {@link Field}s describing a {@link Record}. */
public final class Schema {

    private final List<Field> fields;
    private final Map<String, Field> byName = new LinkedHashMap<>();

    public Schema(List<Field> fields) {
        if (fields == null || fields.isEmpty()) {
            throw new IllegalArgumentException("schema needs at least one field");
        }
        for (Field f : fields) {
            if (byName.containsKey(f.name())) {
                throw new IllegalArgumentException("duplicate field: " + f.name());
            }
            byName.put(f.name(), f);
        }
        this.fields = List.copyOf(fields);
    }

    public static Schema of(Field... fields) {
        return new Schema(List.of(fields));
    }

    public List<Field> fields() {
        return fields;
    }

    public boolean has(String name) {
        return byName.containsKey(name);
    }

    public Field field(String name) {
        Field f = byName.get(name);
        if (f == null) {
            throw new IllegalArgumentException("no such field: " + name);
        }
        return f;
    }

    public List<String> names() {
        return new ArrayList<>(byName.keySet());
    }
}
