package com.dharmaeswar.connectors.connectors;

import com.dharmaeswar.connectors.CheckpointStore;
import com.dharmaeswar.connectors.ConnectorConfig;
import com.dharmaeswar.connectors.Field;
import com.dharmaeswar.connectors.Record;
import com.dharmaeswar.connectors.Schema;
import com.dharmaeswar.connectors.SourceConnector;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.stream.Stream;

/**
 * Cloud-storage source connector. Reads CSV files from a directory (the
 * local stand-in for an S3/GCS bucket prefix), one file at a time, and
 * records each finished file in the checkpoint store so it is never
 * re-read. The header row defines the schema; values are typed from the
 * column names ({@code *_id} / {@code *_at} are LONG, {@code amount*} and
 * {@code *score} are DOUBLE, {@code is_*} are BOOLEAN, the rest STRING).
 *
 * <p>This connector does real file I/O; only the cloud bucket itself is
 * simulated by a local directory.</p>
 */
public class FileSourceConnector implements SourceConnector {

    private Path directory;
    private CheckpointStore checkpoints;
    private String name = "files";
    private Schema schema;
    private List<Path> files = List.of();
    private int fileIndex = 0;
    private List<Record> current = List.of();
    private int offsetInFile = 0;
    private boolean opened;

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
        directory = Path.of(config.require("directory"));
        if (!Files.isDirectory(directory)) {
            throw new IllegalArgumentException("not a directory: " + directory);
        }
    }

    @Override
    public void open() {
        try (Stream<Path> stream = Files.list(directory)) {
            files = stream.filter(p -> p.toString().endsWith(".csv"))
                    .sorted()
                    .toList();
        } catch (IOException e) {
            throw new IllegalStateException("cannot list directory " + directory, e);
        }
        fileIndex = 0;
        current = List.of();
        offsetInFile = 0;
        opened = true;
        advanceToNextUnprocessedFile();
    }

    @Override
    public List<Record> readBatch(int maxRecords) {
        requireOpen();
        List<Record> batch = new ArrayList<>();
        while (batch.size() < maxRecords && fileIndex < files.size()) {
            while (offsetInFile < current.size() && batch.size() < maxRecords) {
                batch.add(current.get(offsetInFile++));
            }
            if (offsetInFile >= current.size()) {
                markFileDone(files.get(fileIndex));
                fileIndex++;
                advanceToNextUnprocessedFile();
            }
        }
        return batch;
    }

    @Override
    public boolean hasMore() {
        requireOpen();
        return fileIndex < files.size();
    }

    @Override
    public Schema schema() {
        if (schema == null) {
            throw new IllegalStateException("schema is known only after open()");
        }
        return schema;
    }

    @Override
    public void close() {
        opened = false;
    }

    private void advanceToNextUnprocessedFile() {
        while (fileIndex < files.size()) {
            Path file = files.get(fileIndex);
            if (checkpoints != null
                    && checkpoints.get("file." + file.getFileName(), 0) == 1) {
                fileIndex++; // already delivered in a previous run
                continue;
            }
            current = readCsv(file);
            offsetInFile = 0;
            return;
        }
        current = List.of();
    }

    private List<Record> readCsv(Path file) {
        List<String> lines;
        try {
            lines = Files.readAllLines(file);
        } catch (IOException e) {
            throw new IllegalStateException("cannot read file " + file, e);
        }
        if (lines.isEmpty()) {
            return List.of();
        }
        String[] headers = lines.get(0).split(",", -1);
        if (schema == null) {
            schema = inferSchema(headers);
        }
        List<Record> records = new ArrayList<>();
        for (int i = 1; i < lines.size(); i++) {
            if (lines.get(i).isBlank()) {
                continue;
            }
            String[] cells = lines.get(i).split(",", -1);
            Map<String, Object> values = new HashMap<>();
            for (int c = 0; c < headers.length && c < cells.length; c++) {
                values.put(headers[c], cast(headers[c], cells[c].trim()));
            }
            records.add(new Record(schema, values));
        }
        return records;
    }

    private Schema inferSchema(String[] headers) {
        List<Field> fields = new ArrayList<>();
        for (String h : headers) {
            Field.Type type = Field.Type.STRING;
            if (h.endsWith("_id") || h.endsWith("_at")) {
                type = Field.Type.LONG;
            } else if (h.startsWith("amount") || h.endsWith("_score")) {
                type = Field.Type.DOUBLE;
            } else if (h.startsWith("is_")) {
                type = Field.Type.BOOLEAN;
            }
            fields.add(new Field(h, type));
        }
        return new Schema(fields);
    }

    private Object cast(String header, String cell) {
        if (cell.isEmpty()) {
            return null;
        }
        if (header.endsWith("_id") || header.endsWith("_at")) {
            return Long.parseLong(cell);
        }
        if (header.startsWith("amount") || header.endsWith("_score")) {
            return Double.parseDouble(cell);
        }
        if (header.startsWith("is_")) {
            return Boolean.parseBoolean(cell);
        }
        return cell;
    }

    private void markFileDone(Path file) {
        if (checkpoints != null) {
            checkpoints.put("file." + file.getFileName(), 1);
            checkpoints.save();
        }
    }

    private void requireOpen() {
        if (!opened) {
            throw new IllegalStateException("connector not open: " + name);
        }
    }
}
