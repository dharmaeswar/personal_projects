package com.dharmaeswar.connectors;

import java.util.List;

/**
 * Shared runtime: pulls batches from a source, writes them to a sink,
 * retries transient failures, quarantines records that never succeed,
 * and checkpoints progress so a restart resumes instead of re-reading.
 */
public final class ConnectorRuntime {

    public record RunResult(long read, long written, int deadLettered, int errors) {
    }

    private final ConnectorMetrics metrics;
    private final DeadLetterQueue deadLetterQueue;
    private final CheckpointStore checkpoints;
    private final int maxRetries;

    public ConnectorRuntime(ConnectorMetrics metrics, DeadLetterQueue deadLetterQueue,
                            CheckpointStore checkpoints, int maxRetries) {
        if (maxRetries < 0) {
            throw new IllegalArgumentException("maxRetries must be >= 0");
        }
        this.metrics = metrics;
        this.deadLetterQueue = deadLetterQueue;
        this.checkpoints = checkpoints;
        this.maxRetries = maxRetries;
    }

    public RunResult run(SourceConnector source, SinkConnector sink, int batchSize) {
        long read = 0;
        long written = 0;
        int errors = 0;
        source.open();
        sink.open();
        try {
            while (source.hasMore()) {
                List<Record> batch = source.readBatch(batchSize);
                if (batch.isEmpty()) {
                    break;
                }
                metrics.addBatch();
                metrics.addRead(batch.size());
                read += batch.size();
                boolean ok = writeWithRetry(sink, batch);
                if (ok) {
                    metrics.addWritten(batch.size());
                    written += batch.size();
                } else {
                    errors++;
                    metrics.addError();
                    for (Record r : batch) {
                        deadLetterQueue.add(r, "sink write failed after "
                                + (maxRetries + 1) + " attempts");
                    }
                }
                checkpoints.save();
            }
        } finally {
            source.close();
            sink.close();
        }
        return new RunResult(read, written, deadLetterQueue.size(), errors);
    }

    private boolean writeWithRetry(SinkConnector sink, List<Record> batch) {
        for (int attempt = 0; attempt <= maxRetries; attempt++) {
            try {
                sink.write(batch);
                return true;
            } catch (RuntimeException e) {
                if (attempt == maxRetries) {
                    return false;
                }
            }
        }
        return false;
    }
}
