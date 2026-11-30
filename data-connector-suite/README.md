# Data Connector Suite

A portfolio project for a **Backend Software Engineer — Data Connectors** role
(Java, data ingestion/integration, Kafka-style streaming, Kubernetes-style
deployment concerns). It builds the kind of system the role owns: a pluggable
connector framework that moves data from databases, web services, cloud
storage, and streaming systems into a platform — with a developer SDK, a
shared runtime, and observability/diagnostics.

**All data is synthetic.** No real database, broker, cloud bucket, or customer
system is touched.

## Problem statement

Every customer system speaks a different protocol — JDBC tables, paginated
REST APIs, CSV files in cloud storage, Kafka topics — but the platform wants
one way to build, test, distribute, and run a connection. Without shared
infrastructure, each integration is bespoke: its own retry logic, its own
checkpointing, its own way of reporting health, and no safe way to retire
an old implementation.

This project fixes that with one shared suite:

- **Connector SDK** (`connectors/`) — `SourceConnector` / `SinkConnector`
  interfaces, typed `Schema` + `Record`, and `ConnectorConfig` with
  fail-fast required keys, so a new connector is a small class, not a
  new framework.
- **Four source connectors** — JDBC table source with watermark-based
  incremental reads; paginated REST source with cursor resume; file
  (cloud-storage) source that reads CSV and never re-reads a finished file;
  Kafka-style streaming source with per-partition offsets and consumer lag.
- **Shared runtime** (`ConnectorRuntime`) — batches source → sink, retries
  transient sink failures, quarantines records that never succeed into a
  dead-letter queue, and checkpoints progress so restarts resume.
- **Observability** (`ConnectorMetrics`, `Diagnostics`) — per-connector
  counters and a plain-language health report (OK / DEGRADED / FAILED)
  with a hint on what to fix.
- **Distribution** (`ConnectorRegistry`, `ConnectorManifest`) — connectors
  are registered by name with a manifest (version, kind, required config),
  so a build can pack and distribute them as versioned artifacts.

## Layout

```
data-connector-suite/
  pom.xml
  src/main/java/com/dharmaeswar/connectors/
    Field.java, Schema.java, Record.java        (typed records)
    ConnectorConfig.java                       (settings)
    Connector.java, SourceConnector.java,
    SinkConnector.java                         (SDK interfaces)
    CheckpointStore.java                       (durable offsets)
    DeadLetterQueue.java                       (quarantined records)
    ConnectorMetrics.java, Diagnostics.java    (observability)
    ConnectorManifest.java, ConnectorRegistry.java (distribution)
    ConnectorRuntime.java                      (shared runtime)
    connectors/
      JdbcSourceConnector.java                 (watermark incremental reads)
      RestSourceConnector.java                 (paginated REST polling)
      FileSourceConnector.java                 (CSV / cloud-storage files)
      StreamingSourceConnector.java            (Kafka-style partitions)
      LoggingSinkConnector.java                (collecting sink)
    demo/Demo.java                             (end-to-end demo)
  src/test/java/com/dharmaeswar/connectors/
    ConnectorSuiteTest.java                    (17 tests)
```

## Run it

```bash
mvn -q test          # 17 tests
mvn -q package       # builds target/data-connector-suite-1.0.0.jar
java -cp target/data-connector-suite-1.0.0.jar com.dharmaeswar.connectors.demo.Demo
```

The demo registers 3 connectors, runs a JDBC source (3 customers), a REST
source (2 pages, 3 orders), a file source (2 CSV files, 3 events), and a
streaming source (2 partitions, 3 events), then prints metrics and a
diagnostics report for each. Checkpoints and the demo bucket live in a
temporary directory printed at the end.

Demo output (summary): 3 customers, 3 orders, and 3 file events read and
written with 0 errors; the streaming run reads 3 events with lag 0 after
the run; every connector reports status OK.

## Honest limits (also in the resume)

- Java 21, Maven, JUnit 5 only. The build uses Maven; **no Gradle plugin
  is built here** — the role asks for deep Gradle plugin expertise and
  that is a gap (see the resume's match table).
- No real JDBC driver, database, HTTP client, cloud storage, or Kafka
  broker is used. The JDBC table, REST pages, and streaming topic are
  in-memory stands-ins; the watermark logic, pagination/cursor logic,
  partition offsets, retries, DLQ, and checkpoint resume are the real,
  tested behaviour. Only the file connector does real I/O (local CSV
  files standing in for a cloud bucket prefix).
- No Kubernetes deployment is run; the registry/manifest model shows how
  connectors would be packaged and distributed for one.
- Synthetic demo data; no production system, customer, or incident
  history is claimed.
