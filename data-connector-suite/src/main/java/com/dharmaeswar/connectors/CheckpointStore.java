package com.dharmaeswar.connectors;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.Map;
import java.util.Properties;

/**
 * Durable per-connector offsets (watermarks, page cursors, file lists).
 * Stored as a .properties file so a connector resumes where it stopped
 * instead of re-reading the whole source.
 */
public final class CheckpointStore {

    private final Path file;
    private final Map<String, Long> offsets = new HashMap<>();

    public CheckpointStore(Path file) {
        this.file = file;
        load();
    }

    private void load() {
        if (!Files.exists(file)) {
            return;
        }
        Properties props = new Properties();
        try (InputStream in = Files.newInputStream(file)) {
            props.load(in);
        } catch (IOException e) {
            throw new IllegalStateException("cannot read checkpoint file " + file, e);
        }
        for (String key : props.stringPropertyNames()) {
            try {
                offsets.put(key, Long.parseLong(props.getProperty(key)));
            } catch (NumberFormatException ignored) {
                // A corrupt entry is ignored; the connector restarts from 0.
            }
        }
    }

    public long get(String key, long defaultValue) {
        return offsets.getOrDefault(key, defaultValue);
    }

    public void put(String key, long value) {
        offsets.put(key, value);
    }

    public void save() {
        Properties props = new Properties();
        offsets.forEach((k, v) -> props.setProperty(k, Long.toString(v)));
        try {
            Files.createDirectories(file.getParent());
            try (OutputStream out = Files.newOutputStream(file)) {
                props.store(out, "connector checkpoints");
            }
        } catch (IOException e) {
            throw new IllegalStateException("cannot write checkpoint file " + file, e);
        }
    }
}
