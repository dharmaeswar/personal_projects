package com.dharmaeswar.connectors;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.function.Supplier;

/** Registry of available connectors: build one by name, list what exists. */
public final class ConnectorRegistry {

    private final Map<String, Supplier<SourceConnector>> sources = new LinkedHashMap<>();
    private final Map<String, ConnectorManifest> manifests = new LinkedHashMap<>();

    public void registerSource(String name, ConnectorManifest manifest,
                               Supplier<SourceConnector> factory) {
        if (!name.equals(manifest.name())) {
            throw new IllegalArgumentException("registry name and manifest name differ");
        }
        sources.put(name, factory);
        manifests.put(name, manifest);
    }

    public SourceConnector createSource(String name) {
        Supplier<SourceConnector> factory = sources.get(name);
        if (factory == null) {
            throw new IllegalArgumentException("no source connector registered: " + name);
        }
        return factory.get();
    }

    public ConnectorManifest manifest(String name) {
        ConnectorManifest m = manifests.get(name);
        if (m == null) {
            throw new IllegalArgumentException("no manifest registered: " + name);
        }
        return m;
    }

    public List<String> listSources() {
        return new ArrayList<>(sources.keySet());
    }
}
