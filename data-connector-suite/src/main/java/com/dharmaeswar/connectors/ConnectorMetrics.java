package com.dharmaeswar.connectors;

import java.util.concurrent.atomic.AtomicLong;

/** Counters a connector updates as it runs; read by {@link Diagnostics}. */
public final class ConnectorMetrics {

    private final AtomicLong recordsRead = new AtomicLong();
    private final AtomicLong recordsWritten = new AtomicLong();
    private final AtomicLong errors = new AtomicLong();
    private final AtomicLong batches = new AtomicLong();
    private final long startedAtMillis = System.currentTimeMillis();

    public void addRead(long n) {
        recordsRead.addAndGet(n);
    }

    public void addWritten(long n) {
        recordsWritten.addAndGet(n);
    }

    public void addError() {
        errors.incrementAndGet();
    }

    public void addBatch() {
        batches.incrementAndGet();
    }

    public long recordsRead() {
        return recordsRead.get();
    }

    public long recordsWritten() {
        return recordsWritten.get();
    }

    public long errors() {
        return errors.get();
    }

    public long batches() {
        return batches.get();
    }

    public long uptimeMillis() {
        return System.currentTimeMillis() - startedAtMillis;
    }

    @Override
    public String toString() {
        return "read=" + recordsRead() + " written=" + recordsWritten()
                + " errors=" + errors() + " batches=" + batches()
                + " uptimeMs=" + uptimeMillis();
    }
}
