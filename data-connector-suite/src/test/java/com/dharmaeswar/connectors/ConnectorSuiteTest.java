package com.dharmaeswar.connectors;

import com.dharmaeswar.connectors.connectors.FileSourceConnector;
import com.dharmaeswar.connectors.connectors.JdbcSourceConnector;
import com.dharmaeswar.connectors.connectors.LoggingSinkConnector;
import com.dharmaeswar.connectors.connectors.RestSourceConnector;
import com.dharmaeswar.connectors.connectors.StreamingSourceConnector;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

class ConnectorSuiteTest {

    private static Schema customerSchema() {
        return Schema.of(new Field("customer_id", Field.Type.LONG),
                new Field("name", Field.Type.STRING),
                new Field("updated_at", Field.Type.LONG));
    }

    private static Schema orderSchema() {
        return Schema.of(new Field("order_id", Field.Type.LONG),
                new Field("amount", Field.Type.DOUBLE));
    }

    private static Schema eventSchema() {
        return Schema.of(new Field("event_id", Field.Type.LONG),
                new Field("event_type", Field.Type.STRING));
    }

    // --- Schema / Record ---

    @Test
    void schemaRejectsDuplicateFields() {
        assertThrows(IllegalArgumentException.class, () -> Schema.of(
                new Field("id", Field.Type.LONG), new Field("id", Field.Type.STRING)));
    }

    @Test
    void recordRejectsWrongType() {
        assertThrows(IllegalArgumentException.class, () ->
                Record.of(customerSchema(), "customer_id", "not-a-long",
                        "name", "Acme", "updated_at", 1L));
    }

    @Test
    void recordRejectsUnknownField() {
        assertThrows(IllegalArgumentException.class, () ->
                Record.of(customerSchema(), "nope", 1L));
    }

    // --- ConnectorConfig ---

    @Test
    void configRequireThrowsWhenMissing() {
        assertThrows(IllegalArgumentException.class,
                () -> ConnectorConfig.of("a", "1").require("b"));
    }

    @Test
    void configGetIntFallsBackAndValidates() {
        ConnectorConfig c = ConnectorConfig.of("n", "7");
        assertEquals(7, c.getInt("n", 1));
        assertEquals(3, c.getInt("missing", 3));
        assertThrows(IllegalArgumentException.class,
                () -> ConnectorConfig.of("n", "x").getInt("n", 1));
    }

    // --- JDBC source ---

    private JdbcSourceConnector jdbcWithRows(List<Map<String, Object>> rows) {
        JdbcSourceConnector jdbc = new JdbcSourceConnector(customerSchema(), "updated_at");
        jdbc.seedTable(rows);
        jdbc.configure(ConnectorConfig.of("name", "jdbc-customers",
                "table", "customers", "jdbc.url", "jdbc:demo:customers"));
        return jdbc;
    }

    @Test
    void jdbcReadsInBatchesAndExhausts() {
        JdbcSourceConnector jdbc = jdbcWithRows(List.of(
                Map.of("customer_id", 1L, "name", "A", "updated_at", 10L),
                Map.of("customer_id", 2L, "name", "B", "updated_at", 20L),
                Map.of("customer_id", 3L, "name", "C", "updated_at", 30L)));
        jdbc.open();
        assertEquals(2, jdbc.readBatch(2).size());
        assertTrue(jdbc.hasMore());
        assertEquals(1, jdbc.readBatch(2).size());
        assertFalse(jdbc.hasMore());
        jdbc.close();
    }

    @Test
    void jdbcResumesFromWatermarkCheckpoint(@TempDir Path tmp) {
        CheckpointStore store = new CheckpointStore(tmp.resolve("cp.properties"));
        JdbcSourceConnector first = jdbcWithRows(List.of(
                Map.of("customer_id", 1L, "name", "A", "updated_at", 10L),
                Map.of("customer_id", 2L, "name", "B", "updated_at", 20L)));
        first.setCheckpoints(store);
        first.open();
        assertEquals(1, first.readBatch(1).size());
        store.save();
        first.close();

        // Second run must skip the row already delivered (watermark 10).
        JdbcSourceConnector second = jdbcWithRows(List.of(
                Map.of("customer_id", 1L, "name", "A", "updated_at", 10L),
                Map.of("customer_id", 2L, "name", "B", "updated_at", 20L)));
        second.setCheckpoints(new CheckpointStore(tmp.resolve("cp.properties")));
        second.open();
        List<Record> batch = second.readBatch(10);
        assertEquals(1, batch.size());
        assertEquals(2L, batch.get(0).getLong("customer_id"));
        second.close();
    }

    @Test
    void jdbcConfigureRequiresTableAndUrl() {
        JdbcSourceConnector jdbc = new JdbcSourceConnector(customerSchema(), "updated_at");
        assertThrows(IllegalArgumentException.class,
                () -> jdbc.configure(ConnectorConfig.of("name", "x")));
    }

    // --- REST source ---

    @Test
    void restPagesAcrossBoundaries() {
        RestSourceConnector rest = new RestSourceConnector(orderSchema());
        rest.seedPages(List.of(
                List.of(Map.of("order_id", 1L, "amount", 5.0),
                        Map.of("order_id", 2L, "amount", 6.0)),
                List.of(Map.of("order_id", 3L, "amount", 7.0))));
        rest.configure(ConnectorConfig.of("name", "rest-orders",
                "endpoint", "https://api.demo.example/orders", "page.size", "2"));
        rest.open();
        assertEquals(2, rest.readBatch(2).size());
        assertTrue(rest.hasMore());
        List<Record> tail = rest.readBatch(2);
        assertEquals(1, tail.size());
        assertEquals(3L, tail.get(0).getLong("order_id"));
        assertFalse(rest.hasMore());
        rest.close();
    }

    // --- File source ---

    @Test
    void fileSourceReadsCsvAndSkipsProcessedFiles(@TempDir Path tmp) throws Exception {
        Path dir = tmp.resolve("bucket");
        Files.createDirectories(dir);
        Files.writeString(dir.resolve("a.csv"),
                "event_id,event_type,amount\n1,click,4.5\n2,purchase,19.99\n");
        Files.writeString(dir.resolve("b.csv"),
                "event_id,event_type,amount\n3,click,0.0\n");
        CheckpointStore store = new CheckpointStore(tmp.resolve("cp.properties"));

        FileSourceConnector first = new FileSourceConnector();
        first.setCheckpoints(store);
        first.configure(ConnectorConfig.of("name", "file-events",
                "directory", dir.toString()));
        first.open();
        assertEquals(3, first.readBatch(10).size());
        assertFalse(first.hasMore());
        first.close();

        // Second run: both files are checkpointed, nothing left to read.
        FileSourceConnector second = new FileSourceConnector();
        second.setCheckpoints(new CheckpointStore(tmp.resolve("cp.properties")));
        second.configure(ConnectorConfig.of("name", "file-events",
                "directory", dir.toString()));
        second.open();
        assertFalse(second.hasMore());
        assertEquals(0, second.readBatch(10).size());
        second.close();
    }

    // --- Streaming source ---

    @Test
    void streamingResumesFromPartitionOffsets(@TempDir Path tmp) {
        CheckpointStore store = new CheckpointStore(tmp.resolve("cp.properties"));
        StreamingSourceConnector stream = new StreamingSourceConnector(eventSchema());
        stream.seedPartitions(List.of(
                List.of(Record.of(eventSchema(), "event_id", 1L, "event_type", "a"),
                        Record.of(eventSchema(), "event_id", 2L, "event_type", "b")),
                List.of(Record.of(eventSchema(), "event_id", 3L, "event_type", "c"))));
        stream.setCheckpoints(store);
        stream.configure(ConnectorConfig.of("name", "stream-events",
                "topic", "t", "partitions", "2"));
        stream.open();
        assertEquals(2, stream.readBatch(2).size());
        assertEquals(1L, stream.lag());
        store.save();
        stream.close();

        StreamingSourceConnector resumed = new StreamingSourceConnector(eventSchema());
        resumed.seedPartitions(List.of(
                List.of(Record.of(eventSchema(), "event_id", 1L, "event_type", "a"),
                        Record.of(eventSchema(), "event_id", 2L, "event_type", "b")),
                List.of(Record.of(eventSchema(), "event_id", 3L, "event_type", "c"))));
        resumed.setCheckpoints(new CheckpointStore(tmp.resolve("cp.properties")));
        resumed.configure(ConnectorConfig.of("name", "stream-events",
                "topic", "t", "partitions", "2"));
        resumed.open();
        assertEquals(1, resumed.readBatch(10).size());
        assertEquals(0L, resumed.lag());
        resumed.close();
    }

    // --- Runtime: retries, DLQ, metrics ---

    @Test
    void runtimeRetriesThenDeadLetters(@TempDir Path tmp) {
        JdbcSourceConnector jdbc = jdbcWithRows(List.of(
                Map.of("customer_id", 1L, "name", "A", "updated_at", 10L)));
        LoggingSinkConnector sink = new LoggingSinkConnector();
        sink.configure(ConnectorConfig.of("name", "sink"));
        sink.failNextWrites(5); // more failures than retries
        ConnectorRuntime runtime = new ConnectorRuntime(new ConnectorMetrics(),
                new DeadLetterQueue(), new CheckpointStore(tmp.resolve("cp.properties")), 2);
        ConnectorRuntime.RunResult result = runtime.run(jdbc, sink, 10);
        assertEquals(1, result.read());
        assertEquals(0, result.written());
        assertEquals(1, result.deadLettered());
        assertEquals(1, result.errors());
        assertTrue(sink.written().isEmpty());
    }

    @Test
    void runtimeRecoversAfterTransientFailure(@TempDir Path tmp) {
        JdbcSourceConnector jdbc = jdbcWithRows(List.of(
                Map.of("customer_id", 1L, "name", "A", "updated_at", 10L)));
        LoggingSinkConnector sink = new LoggingSinkConnector();
        sink.configure(ConnectorConfig.of("name", "sink"));
        sink.failNextWrites(1); // fails once, succeeds on retry
        ConnectorRuntime runtime = new ConnectorRuntime(new ConnectorMetrics(),
                new DeadLetterQueue(), new CheckpointStore(tmp.resolve("cp.properties")), 2);
        ConnectorRuntime.RunResult result = runtime.run(jdbc, sink, 10);
        assertEquals(1, result.written());
        assertEquals(0, result.deadLettered());
        assertEquals(1, sink.written().size());
    }

    // --- Registry, manifest, diagnostics ---

    @Test
    void registryCreatesAndListsConnectors() {
        ConnectorRegistry registry = new ConnectorRegistry();
        registry.registerSource("jdbc-customers",
                new ConnectorManifest("jdbc-customers", "1.0.0", "source",
                        "JDBC source", List.of("name", "table", "jdbc.url")),
                () -> new JdbcSourceConnector(customerSchema(), "updated_at"));
        assertEquals(List.of("jdbc-customers"), registry.listSources());
        SourceConnector created = registry.createSource("jdbc-customers");
        created.configure(ConnectorConfig.of("name", "jdbc-customers",
                "table", "customers", "jdbc.url", "jdbc:demo:customers"));
        assertEquals("jdbc-customers", created.name());
        assertThrows(IllegalArgumentException.class,
                () -> registry.createSource("missing"));
    }

    @Test
    void manifestDescriptorNamesRequiredConfig() {
        ConnectorManifest m = new ConnectorManifest("rest-orders", "1.0.0",
                "source", "REST source", List.of("name", "endpoint"));
        assertTrue(m.descriptor().contains("endpoint"));
    }

    @Test
    void diagnosticsReportsFailedWhenLastErrorPresent() {
        ConnectorMetrics metrics = new ConnectorMetrics();
        assertEquals(Diagnostics.Status.OK, Diagnostics.status(metrics, null));
        metrics.addError();
        assertEquals(Diagnostics.Status.DEGRADED, Diagnostics.status(metrics, null));
        assertEquals(Diagnostics.Status.FAILED, Diagnostics.status(metrics, "boom"));
        assertTrue(Diagnostics.report("x", metrics, "boom", 0).contains("FAILED"));
    }

    @Test
    void checkpointStoreRoundTrips(@TempDir Path tmp) {
        Path file = tmp.resolve("cp.properties");
        CheckpointStore store = new CheckpointStore(file);
        store.put("a", 42);
        store.save();
        assertEquals(42, new CheckpointStore(file).get("a", 0));
        assertEquals(7, new CheckpointStore(file).get("missing", 7));
    }
}
