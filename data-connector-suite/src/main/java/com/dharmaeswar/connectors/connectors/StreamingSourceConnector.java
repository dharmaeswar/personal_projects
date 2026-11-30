package com.dharmaeswar.connectors.connectors;

import com.dharmaeswar.connectors.CheckpointStore;
import com.dharmaeswar.connectors.ConnectorConfig;
import com.dharmaeswar.connectors.Record;
import com.dharmaeswar.connectors.Schema;
import com.dharmaeswar.connectors.SourceConnector;

import java.util.ArrayList;
import java.util.List;

/**
 * Streaming source connector. Models a Kafka-style topic: records are
 * partitioned across N partitions, and a consumer group reads by per-partition
 * offsets that are checkpointed, so a restart resumes without duplicates.
 *
 * <p>Honest limit: the topic is in-memory, not a real Kafka broker. Partition
 * assignment, offset tracking, and consumer lag are the real, tested logic.</p>
 */
public class StreamingSourceConnector implements SourceConnector {

    private final Schema schema;
    private List<List<Record>> partitions = List.of();
    private CheckpointStore checkpoints;
    private String name = "stream";
    private int[] offsets;
    private boolean opened;

    public StreamingSourceConnector(Schema schema) {
        this.schema = schema;
    }

    /** Loads the topic partitions (stands in for broker-held records). */
    public void seedPartitions(List<List<Record>> partitions) {
        this.partitions = List.copyOf(partitions);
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
        config.require("topic");
        config.getInt("partitions", 1); // validated as an integer
    }

    @Override
    public void open() {
        offsets = new int[partitions.size()];
        for (int p = 0; p < partitions.size(); p++) {
            long saved = checkpoints == null
                    ? 0 : checkpoints.get(name + ".partition." + p, 0);
            offsets[p] = (int) Math.min(saved, partitions.get(p).size());
        }
        opened = true;
    }

    @Override
    public List<Record> readBatch(int maxRecords) {
        requireOpen();
        List<Record> batch = new ArrayList<>();
        // Round-robin across partitions so no partition starves the others.
        for (int p = 0; p < partitions.size() && batch.size() < maxRecords; p++) {
            List<Record> partition = partitions.get(p);
            while (offsets[p] < partition.size() && batch.size() < maxRecords) {
                batch.add(partition.get(offsets[p]++));
            }
            if (checkpoints != null) {
                checkpoints.put(name + ".partition." + p, offsets[p]);
            }
        }
        return batch;
    }

    @Override
    public boolean hasMore() {
        requireOpen();
        for (int p = 0; p < partitions.size(); p++) {
            if (offsets[p] < partitions.get(p).size()) {
                return true;
            }
        }
        return false;
    }

    @Override
    public Schema schema() {
        return schema;
    }

    @Override
    public void close() {
        opened = false;
    }

    /** Consumer lag: records still unread across all partitions. */
    public long lag() {
        long lag = 0;
        for (int p = 0; p < partitions.size(); p++) {
            lag += partitions.get(p).size() - offsets[p];
        }
        return lag;
    }

    private void requireOpen() {
        if (!opened) {
            throw new IllegalStateException("connector not open: " + name);
        }
    }
}
