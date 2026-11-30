package com.dharmaeswar.connectors;

/** One column of a {@link Schema}: a name and a value type. */
public record Field(String name, Type type) {

    public enum Type {
        STRING, LONG, DOUBLE, BOOLEAN
    }

    public Field {
        if (name == null || name.isBlank()) {
            throw new IllegalArgumentException("field name must not be blank");
        }
    }

    /** Checks a value against this field's type (null is allowed for any type). */
    public boolean accepts(Object value) {
        if (value == null) {
            return true;
        }
        return switch (type) {
            case STRING -> value instanceof String;
            case LONG -> value instanceof Long || value instanceof Integer;
            case DOUBLE -> value instanceof Double || value instanceof Float
                    || value instanceof Long || value instanceof Integer;
            case BOOLEAN -> value instanceof Boolean;
        };
    }
}
