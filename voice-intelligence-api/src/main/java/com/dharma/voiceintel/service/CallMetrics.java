package com.dharma.voiceintel.service;

import java.util.concurrent.atomic.AtomicLong;

/** In-memory counters behind GET /v1/metrics. */
public class CallMetrics {
    private final AtomicLong callsCreated = new AtomicLong(0);
    private final AtomicLong callsProcessed = new AtomicLong(0);
    private final AtomicLong callsFailed = new AtomicLong(0);
    private final AtomicLong idempotentReplays = new AtomicLong(0);

    public void created() { callsCreated.incrementAndGet(); }
    public void processed() { callsProcessed.incrementAndGet(); }
    public void failed() { callsFailed.incrementAndGet(); }
    public void replay() { idempotentReplays.incrementAndGet(); }

    public long getCallsCreated() { return callsCreated.get(); }
    public long getCallsProcessed() { return callsProcessed.get(); }
    public long getCallsFailed() { return callsFailed.get(); }
    public long getIdempotentReplays() { return idempotentReplays.get(); }
}
