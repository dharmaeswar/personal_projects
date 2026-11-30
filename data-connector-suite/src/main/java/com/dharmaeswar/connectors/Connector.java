package com.dharmaeswar.connectors;

/** Base lifecycle every connector implements. */
public interface Connector {

    /** Stable connector name, e.g. "jdbc-customers". */
    String name();

    /** Validate and store settings; called once before {@link #open()}. */
    void configure(ConnectorConfig config);

    /** Allocate resources (connections, file handles, threads). */
    void open();

    /** Release resources. Safe to call more than once. */
    void close();
}
