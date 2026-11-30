package com.dharmaeswar.connectors.connectors;

import com.dharmaeswar.connectors.CheckpointStore;
import com.dharmaeswar.connectors.ConnectorConfig;
import com.dharmaeswar.connectors.Field;
import com.dharmaeswar.connectors.Record;
import com.dharmaeswar.connectors.Schema;
import com.dharmaeswar.connectors.SourceConnector;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/**
 * Database source connector. Reads a table incrementally using a watermark
 * column (e.g. updated_at): each batch returns rows whose watermark is above
 * the stored checkpoint, so restarts never re-read old rows.
 *
 * <p>Honest limit: no real JDBC driver or database is used here. The table is
 * an in-memory list of rows standing in for a JDBC result set; the watermark
 * logic, batching, and checkpoint resume are the real, tested behaviour.
 * In production this maps to a JDBC query of the form
 * {@code SELECT ... FROM table WHERE watermark > ? ORDER BY watermark}.</p>
 */
public class JdbcSourceConnector implements SourceConnector {

    private final Schema schema;
    private final String watermarkColumn;
    private List<Map<String, Object>> table = List.of();
    private CheckpointStore checkpoints;
    private String name = "jdbc";
    private long watermark = 0;
    private int cursor = 0;
    private boolean opened;

    public JdbcSourceConnector(Schema schema, String watermarkColumn) {
        this.schema = schema;
        this.watermarkColumn = watermarkColumn;
    }

    /** Loads the table rows (stands in for the JDBC result set). */
    public void seedTable(List<Map<String, Object>> rows) {
        this.table = List.copyOf(rows);
    }

    public void setCheckpoints(CheckpointStore checkpoints) {
        this.checkpoints = checkpoints;
    }

    @Override
    public String name() {
        return name;
    }

    @Override
    public void configure(ConnectorConfig config) {
        name = config.require("name");
        // table / connection settings are required so a misconfigured
        // connector fails fast instead of silently reading nothing.
        config.require("table");
        config.require("jdbc.url");
    }

    @Override
    public void open() {
        if (checkpoints != null) {
            watermark = checkpoints.get(name + ".watermark", 0);
        }
        // Skip rows at or below the stored watermark (already delivered).
        cursor = 0;
        while (cursor < table.size()
                && watermarkOf(table.get(cursor)) <= watermark) {
            cursor++;
        }
        opened = true;
    }

    @Override
    public List<Record> readBatch(int maxRecords) {
        requireOpen();
        List<Record> batch = new ArrayList<>();
        while (cursor < table.size() && batch.size() < maxRecords) {
            Map<String, Object> row = table.get(cursor++);
            batch.add(new Record(schema, row));
            watermark = Math.max(watermark, watermarkOf(row));
        }
        if (checkpoints != null) {
            checkpoints.put(name + ".watermark", watermark);
        }
        return batch;
    }

    @Override
    public boolean hasMore() {
        requireOpen();
        return cursor < table.size();
    }

    @Override
    public Schema schema() {
        return schema;
    }

    @Override
    public void close() {
        opened = false;
    }

    private long watermarkOf(Map<String, Object> row) {
        Object v = row.get(watermarkColumn);
        return v == null ? 0L : ((Number) v).longValue();
    }

    private void requireOpen() {
        if (!opened) {
            throw new IllegalStateException("connector not open: " + name);
        }
    }
}
