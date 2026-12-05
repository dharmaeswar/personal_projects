-- ATO Dispatch & Operations Tools — PostgreSQL schema.
-- The TypeScript store in src/store.ts mirrors these tables in memory so the
-- demo runs without a database server; the DDL below is the production shape
-- for the same data model (PostgreSQL 15+).

CREATE TABLE IF NOT EXISTS terminals (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    city        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS trucks (
    id                    TEXT PRIMARY KEY,
    unit                  TEXT NOT NULL UNIQUE,
    terminal_id           TEXT NOT NULL REFERENCES terminals (id),
    status                TEXT NOT NULL CHECK (status IN
                              ('available', 'dispatched', 'in_yard',
                               'maintenance', 'out_of_service')),
    trailer_id            TEXT REFERENCES assets (id),
    miles_since_inspection INTEGER NOT NULL CHECK (miles_since_inspection >= 0),
    odometer_miles        INTEGER NOT NULL CHECK (odometer_miles >= 0)
);

CREATE TABLE IF NOT EXISTS assets (
    id          TEXT PRIMARY KEY,
    kind        TEXT NOT NULL CHECK (kind IN ('trailer', 'dolly')),
    unit        TEXT NOT NULL UNIQUE,
    status      TEXT NOT NULL CHECK (status IN ('available', 'in_use', 'maintenance')),
    terminal_id TEXT NOT NULL REFERENCES terminals (id)
);

CREATE TABLE IF NOT EXISTS yard_slots (
    id          TEXT PRIMARY KEY,
    terminal_id TEXT NOT NULL REFERENCES terminals (id),
    slot        TEXT NOT NULL,
    truck_id    TEXT UNIQUE REFERENCES trucks (id),
    UNIQUE (terminal_id, slot)
);

CREATE TABLE IF NOT EXISTS dispatches (
    id                   TEXT PRIMARY KEY,
    reference            TEXT NOT NULL UNIQUE,
    origin_terminal_id   TEXT NOT NULL REFERENCES terminals (id),
    destination_terminal_id TEXT NOT NULL REFERENCES terminals (id),
    truck_id             TEXT REFERENCES trucks (id),
    trailer_id           TEXT REFERENCES assets (id),
    cargo                TEXT NOT NULL,
    scheduled_departure  TIMESTAMPTZ NOT NULL,
    status               TEXT NOT NULL CHECK (status IN
                               ('scheduled', 'launched', 'in_transit',
                                'delivered', 'on_hold', 'cancelled')),
    assignment_note      TEXT,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (origin_terminal_id <> destination_terminal_id)
);

CREATE TABLE IF NOT EXISTS ops_exceptions (
    id           TEXT PRIMARY KEY,
    dispatch_id  TEXT NOT NULL REFERENCES dispatches (id),
    kind         TEXT NOT NULL CHECK (kind IN ('delay', 'recovery', 'service_hold')),
    detail       TEXT NOT NULL,
    status       TEXT NOT NULL CHECK (status IN ('open', 'resolved')),
    resolution   TEXT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    resolved_at  TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS audit_events (
    id         TEXT PRIMARY KEY,
    at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    actor      TEXT NOT NULL,
    action     TEXT NOT NULL,
    entity     TEXT NOT NULL,
    entity_id  TEXT NOT NULL,
    detail     TEXT NOT NULL
);

-- Lookups the dispatch board uses on every load.
CREATE INDEX IF NOT EXISTS idx_trucks_terminal_status
    ON trucks (terminal_id, status);
CREATE INDEX IF NOT EXISTS idx_dispatches_status
    ON dispatches (status, scheduled_departure);
CREATE INDEX IF NOT EXISTS idx_exceptions_open
    ON ops_exceptions (status, dispatch_id) WHERE status = 'open';
CREATE INDEX IF NOT EXISTS idx_audit_entity
    ON audit_events (entity, entity_id, at DESC);
