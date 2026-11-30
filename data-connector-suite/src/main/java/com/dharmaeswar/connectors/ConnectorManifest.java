package com.dharmaeswar.connectors;

import java.util.List;

/**
 * Distribution metadata for one connector: what a build packs into a
 * distributable artifact so the platform can install and run it.
 */
public record ConnectorManifest(
        String name,
        String version,
        String kind,
        String description,
        List<String> requiredConfigKeys) {

    public ConnectorManifest {
        if (name == null || name.isBlank()) {
            throw new IllegalArgumentException("manifest name must not be blank");
        }
        if (requiredConfigKeys == null) {
            throw new IllegalArgumentException("requiredConfigKeys must not be null");
        }
    }

    /** One-line descriptor, as printed into a distribution index. */
    public String descriptor() {
        return name + "@" + version + " [" + kind + "] " + description
                + " | requires: " + String.join(", ", requiredConfigKeys);
    }
}
