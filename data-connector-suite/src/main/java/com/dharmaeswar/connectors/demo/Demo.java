package com.dharmaeswar.connectors.demo;

import com.dharmaeswar.connectors.CheckpointStore;
import com.dharmaeswar.connectors.ConnectorConfig;
import com.dharmaeswar.connectors.ConnectorManifest;
import com.dharmaeswar.connectors.ConnectorMetrics;
import com.dharmaeswar.connectors.ConnectorRegistry;
import com.dharmaeswar.connectors.ConnectorRuntime;
import com.dharmaeswar.connectors.DeadLetterQueue;
import com.dharmaeswar.connectors.Diagnostics;
import com.dharmaeswar.connectors.Field;
import com.dharmaeswar.connectors.Record;
import com.dharmaeswar.connectors.Schema;
import com.dharmaeswar.connectors.connectors.FileSourceConnector;
import com.dharmaeswar.connectors.connectors.JdbcSourceConnector;
import com.dharmaeswar.connectors.connectors.LoggingSinkConnector;
import com.dharmaeswar.connectors.connectors.RestSourceConnector;
import com.dharmaeswar.connectors.connectors.StreamingSourceConnector;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;

/**
 * End-to-end demo: builds a connector registry, runs a JDBC source, a REST
 * source, a file (cloud-storage) source, and a streaming source through the
 * shared runtime, and prints metrics and diagnostics for each.
 *
 * <p>Run: {@code mvn -q compile exec:java ...} is not wired up; use
 * {@code mvn package} then {@code java -cp target/data-connector-suite-1.0.0.jar
 * com.dharmaeswar.connectors.demo.Demo}, or run the class from your IDE.
 * All data is synthetic.</p>
 */
public class Demo {

    public static void main(String[] args) throws Exception {
        Path workDir = Files.createTempDirectory("connector-demo");
        CheckpointStore checkpoints =
                new CheckpointStore(workDir.resolve("checkpoints.properties"));

        ConnectorRegistry registry = new ConnectorRegistry();
        registry.registerSource("jdbc-customers",
                new ConnectorManifest("jdbc-customers", "1.0.0", "source",
                        "Incremental JDBC table source (watermark-based)",
                        List.of("name", "table", "jdbc.url")),
                () -> new JdbcSourceConnector(customerSchema(), "updated_at"));
        registry.registerSource("rest-orders",
                new ConnectorManifest("rest-orders", "1.0.0", "source",
                        "Paginated REST source", List.of("name", "endpoint")),
                () -> new RestSourceConnector(orderSchema()));
        registry.registerSource("stream-events",
                new ConnectorManifest("stream-events", "1.0.0", "source",
                        "Kafka-style streaming source", List.of("name", "topic")),
                () -> new StreamingSourceConnector(eventSchema()));

        System.out.println("Registered connectors: " + registry.listSources());
        System.out.println(registry.manifest("jdbc-customers").descriptor());

        // 1. JDBC source -> sink
        JdbcSourceConnector jdbc = (JdbcSourceConnector) registry.createSource("jdbc-customers");
        jdbc.seedTable(List.of(
                Map.of("customer_id", 1L, "name", "Acme", "updated_at", 100L),
                Map.of("customer_id", 2L, "name", "Globex", "updated_at", 200L),
                Map.of("customer_id", 3L, "name", "Initech", "updated_at", 300L)));
        jdbc.setCheckpoints(checkpoints);
        jdbc.configure(ConnectorConfig.of("name", "jdbc-customers",
                "table", "customers", "jdbc.url", "jdbc:demo:customers"));
        runOne("jdbc-customers", jdbc, checkpoints);

        // 2. REST source -> sink (2 pages of orders)
        RestSourceConnector rest = (RestSourceConnector) registry.createSource("rest-orders");
        rest.seedPages(List.of(
                List.of(Map.of("order_id", 10L, "amount", 99.5),
                        Map.of("order_id", 11L, "amount", 12.0)),
                List.of(Map.of("order_id", 12L, "amount", 250.0))));
        rest.configure(ConnectorConfig.of("name", "rest-orders",
                "endpoint", "https://api.demo.example/orders", "page.size", "2"));
        runOne("rest-orders", rest, checkpoints);

        // 3. File (cloud-storage) source -> sink
        Path bucket = workDir.resolve("bucket");
        Files.createDirectories(bucket);
        Files.writeString(bucket.resolve("events-001.csv"),
                "event_id,event_type,amount\n1,click,4.5\n2,purchase,19.99\n");
        Files.writeString(bucket.resolve("events-002.csv"),
                "event_id,event_type,amount\n3,click,0.0\n");
        FileSourceConnector files = new FileSourceConnector();
        files.setCheckpoints(checkpoints);
        files.configure(ConnectorConfig.of("name", "file-events",
                "directory", bucket.toString()));
        runOne("file-events", files, checkpoints);

        // 4. Streaming source -> sink
        StreamingSourceConnector stream =
                (StreamingSourceConnector) registry.createSource("stream-events");
        stream.seedPartitions(List.of(
                List.of(Record.of(eventSchema(), "event_id", 1L, "event_type", "login"),
                        Record.of(eventSchema(), "event_id", 2L, "event_type", "logout")),
                List.of(Record.of(eventSchema(), "event_id", 3L, "event_type", "purchase"))));
        stream.setCheckpoints(checkpoints);
        stream.configure(ConnectorConfig.of("name", "stream-events",
                "topic", "user-events", "partitions", "2"));
        ConnectorMetrics streamMetrics = new ConnectorMetrics();
        LoggingSinkConnector streamSink = new LoggingSinkConnector();
        streamSink.configure(ConnectorConfig.of("name", "stream-sink"));
        ConnectorRuntime.RunResult r = new ConnectorRuntime(streamMetrics,
                new DeadLetterQueue(), checkpoints, 2)
                .run(stream, streamSink, 2);
        System.out.println("stream-events: read=" + r.read() + " written=" + r.written()
                + " dlq=" + r.deadLettered() + " errors=" + r.errors()
                + " lagAfterRun=" + stream.lag());
        System.out.println(Diagnostics.report("stream-events", streamMetrics, null, stream.lag()));
        System.out.println("Demo work dir (checkpoints + bucket): " + workDir);
    }

    private static void runOne(String label, com.dharmaeswar.connectors.SourceConnector source,
                               CheckpointStore checkpoints) {
        ConnectorMetrics metrics = new ConnectorMetrics();
        LoggingSinkConnector sink = new LoggingSinkConnector();
        sink.configure(ConnectorConfig.of("name", label + "-sink"));
        ConnectorRuntime.RunResult r = new ConnectorRuntime(metrics,
                new DeadLetterQueue(), checkpoints, 2).run(source, sink, 2);
        System.out.println(label + ": read=" + r.read() + " written=" + r.written()
                + " dlq=" + r.deadLettered() + " errors=" + r.errors()
                + " sinkGot=" + sink.written().size());
        System.out.println(Diagnostics.report(label, metrics, null, 0));
    }

    static Schema customerSchema() {
        return Schema.of(new Field("customer_id", Field.Type.LONG),
                new Field("name", Field.Type.STRING),
                new Field("updated_at", Field.Type.LONG));
    }

    static Schema orderSchema() {
        return Schema.of(new Field("order_id", Field.Type.LONG),
                new Field("amount", Field.Type.DOUBLE));
    }

    static Schema eventSchema() {
        return Schema.of(new Field("event_id", Field.Type.LONG),
                new Field("event_type", Field.Type.STRING));
    }
}
