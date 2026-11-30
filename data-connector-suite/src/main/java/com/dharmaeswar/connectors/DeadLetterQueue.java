package com.dharmaeswar.connectors;

import java.util.ArrayList;
import java.util.List;

/** Records that failed every retry, kept with the reason instead of being lost. */
public final class DeadLetterQueue {

    public record FailedRecord(Record record, String reason) {
    }

    private final List<FailedRecord> failed = new ArrayList<>();

    public void add(Record record, String reason) {
        failed.add(new FailedRecord(record, reason));
    }

    public int size() {
        return failed.size();
    }

    public List<FailedRecord> all() {
        return List.copyOf(failed);
    }
}
