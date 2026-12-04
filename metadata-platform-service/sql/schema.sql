-- PostgreSQL schema for the Metadata Platform Service.
--
-- This DDL mirrors the in-memory model (templates, catalog instances,
-- lineage graph, event log) so the platform can be persisted in
-- PostgreSQL, the store the TD Software Engineer II role names. It is
-- DDL only: run it with psql against a PostgreSQL database. No live
-- database connection is made or claimed by the Python code, and the
-- local test suite runs against the in-memory store, not this schema.

CREATE TABLE IF NOT EXISTS templates (
    name            TEXT        NOT NULL,
    version         INTEGER     NOT NULL,
    fields          JSONB       NOT NULL,  -- [{name, type, required}]
    deprecated      BOOLEAN     NOT NULL DEFAULT FALSE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (name, version)
);

CREATE TABLE IF NOT EXISTS metadata_instances (
    object_id       TEXT        NOT NULL,
    template_name   TEXT        NOT NULL,
    template_version INTEGER    NOT NULL,
    version         INTEGER     NOT NULL,  -- instance version, 1 on first apply
    values          JSONB       NOT NULL,
    owner           TEXT        NOT NULL DEFAULT '',
    applied_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (object_id, template_name, version),
    FOREIGN KEY (template_name, template_version)
        REFERENCES templates (name, version)
);
CREATE INDEX IF NOT EXISTS idx_instances_template
    ON metadata_instances (template_name, template_version);
CREATE INDEX IF NOT EXISTS idx_instances_owner
    ON metadata_instances (owner);

CREATE TABLE IF NOT EXISTS lineage_nodes (
    node_id         TEXT        PRIMARY KEY,
    kind            TEXT        NOT NULL,  -- file | job | dataset
    label           TEXT        NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS lineage_edges (
    source_id       TEXT        NOT NULL REFERENCES lineage_nodes (node_id),
    derived_id      TEXT        NOT NULL REFERENCES lineage_nodes (node_id),
    relation        TEXT        NOT NULL DEFAULT 'derived_from',
    PRIMARY KEY (source_id, derived_id, relation),
    CHECK (source_id <> derived_id)
);
CREATE INDEX IF NOT EXISTS idx_edges_derived
    ON lineage_edges (derived_id);

CREATE TABLE IF NOT EXISTS metadata_events (
    event_id        TEXT        PRIMARY KEY,  -- idempotent delivery key
    entity_id       TEXT        NOT NULL,
    event_type      TEXT        NOT NULL,
    payload         JSONB       NOT NULL DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_events_entity
    ON metadata_events (entity_id, created_at);

-- Dead-lettered events: malformed events the log refused to apply.
CREATE TABLE IF NOT EXISTS metadata_dead_letters (
    event_id        TEXT        PRIMARY KEY,
    reason          TEXT        NOT NULL,
    payload         JSONB       NOT NULL DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
