package com.dharmaeswar.connectors;

import java.util.List;

/** A connector that writes records into a target system. */
public interface SinkConnector extends Connector {

    /** Write a batch; throws on failure so the runtime can retry or quarantine. */
    void write(List<Record> records);
}
