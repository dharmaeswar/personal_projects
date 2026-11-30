package com.dharmaeswar.connectors;

import java.util.List;

/** A connector that reads records from a source system. */
public interface SourceConnector extends Connector {

    /** Schema of the records this connector produces. */
    Schema schema();

    /**
     * Read the next batch, at most {@code maxRecords} rows.
     * Returns an empty list when the source is caught up.
     */
    List<Record> readBatch(int maxRecords);

    /** True when the source may still have records to read. */
    boolean hasMore();
}
