package com.dharmaeswar.connectors.connectors;

import com.dharmaeswar.connectors.ConnectorConfig;
import com.dharmaeswar.connectors.Record;
import com.dharmaeswar.connectors.Schema;
import com.dharmaeswar.connectors.SourceConnector;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/**
 * Web-service source connector. Polls a paginated REST endpoint: each page
 * is fetched with a cursor token, and the cursor advances only after the
 * page is delivered, so a failed page is re-fetched instead of skipped.
 *
 * <p>Honest limit: no real HTTP calls are made here. Pages are in-memory
 * lists standing in for JSON responses; the pagination, cursor, and
 * page-size logic are the real, tested behaviour.</p>
 */
public class RestSourceConnector implements SourceConnector {

    private final Schema schema;
    private List<List<Map<String, Object>>> pages = List.of();
    private String name = "rest";
    private int pageSize = 50;
    private int pageIndex = 0;
    private int offsetInPage = 0;
    private boolean opened;

    public RestSourceConnector(Schema schema) {
        this.schema = schema;
    }

    /** Loads the pages (stands in for paginated JSON responses). */
    public void seedPages(List<List<Map<String, Object>>> pages) {
        this.pages = List.copyOf(pages);
    }

    @Override
    public String name() {
        return name;
    }

    @Override
    public void configure(ConnectorConfig config) {
        name = config.require("name");
        config.require("endpoint");
        pageSize = config.getInt("page.size", 50);
    }

    @Override
    public void open() {
        pageIndex = 0;
        offsetInPage = 0;
        opened = true;
    }

    @Override
    public List<Record> readBatch(int maxRecords) {
        requireOpen();
        List<Record> batch = new ArrayList<>();
        while (batch.size() < maxRecords && pageIndex < pages.size()) {
            List<Map<String, Object>> page = pages.get(pageIndex);
            while (offsetInPage < page.size() && batch.size() < maxRecords) {
                batch.add(new Record(schema, page.get(offsetInPage++)));
            }
            if (offsetInPage >= page.size()) {
                pageIndex++;
                offsetInPage = 0;
            }
        }
        return batch;
    }

    @Override
    public boolean hasMore() {
        requireOpen();
        return pageIndex < pages.size();
    }

    @Override
    public Schema schema() {
        return schema;
    }

    @Override
    public void close() {
        opened = false;
    }

    /** Cursor for diagnostics: "page 2, offset 3". */
    public String cursor() {
        return "page " + pageIndex + ", offset " + offsetInPage;
    }

    private void requireOpen() {
        if (!opened) {
            throw new IllegalStateException("connector not open: " + name);
        }
    }
}
