package com.dharmaeswar.connectors.connectors;

import com.dharmaeswar.connectors.ConnectorConfig;
import com.dharmaeswar.connectors.Record;
import com.dharmaeswar.connectors.SinkConnector;

import java.util.ArrayList;
import java.util.List;

/** Test/demo sink: collects every written record in memory. */
public class LoggingSinkConnector implements SinkConnector {

    private final List<Record> written = new ArrayList<>();
    private String name = "log-sink";
    private int failNextWrites = 0;

    @Override
    public String name() {
        return name;
    }

    @Override
    public void configure(ConnectorConfig config) {
        name = config.require("name");
    }

    @Override
    public void open() {
    }

    @Override
    public void write(List<Record> records) {
        if (failNextWrites > 0) {
            failNextWrites--;
            throw new RuntimeException("simulated sink failure");
        }
        written.addAll(records);
    }

    @Override
    public void close() {
    }

    /** Makes the next N writes fail, to test runtime retries and the DLQ. */
    public void failNextWrites(int n) {
        this.failNextWrites = n;
    }

    public List<Record> written() {
        return List.copyOf(written);
    }
}
