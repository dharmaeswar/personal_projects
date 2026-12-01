-- PostgreSQL schema for the Venmo-style payments platform.
--
-- Declarative only: it documents the data model the in-memory stores
-- mirror (venmo/identity.py, venmo/ledger.py, venmo/payments.py) and the
-- tables the analytics in venmo/analytics.py query. It has never been
-- applied to a real database; the service runs on in-memory stores.
--
-- Data-model choices:
-- * Money is NUMERIC(19,4), never FLOAT, so cents stay exact.
-- * Every transfer posts one debit + one credit row sharing a
--   reference; the double-entry invariant is
--   SUM(amount) over ledger_entries = total funded.
-- * Payments are idempotent on (sender, idempotency_key): a retried
--   send with the same key returns the original payment instead of
--   posting twice.
-- * Events are append-only; the bus partitions by key hash, so the
--   (topic, partition, offset) key orders each partition's stream.

CREATE TABLE IF NOT EXISTS users (
    user_id            TEXT PRIMARY KEY,
    display_name       TEXT NOT NULL,
    email              TEXT NOT NULL UNIQUE,
    phone              TEXT NOT NULL,
    verification_level TEXT NOT NULL DEFAULT 'unverified'
                       CHECK (verification_level IN
                              ('unverified', 'standard', 'verified')),
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS ledger_entries (
    entry_id     TEXT PRIMARY KEY,
    kind         TEXT NOT NULL CHECK (kind IN ('fund', 'debit', 'credit', 'refund')),
    user_id      TEXT NOT NULL REFERENCES users (user_id),
    amount       NUMERIC(19, 4) NOT NULL CHECK (amount > 0),
    counterparty TEXT NOT NULL,
    reference    TEXT NOT NULL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- Query optimization: limit checks and balance history read by user
-- and time; transfers look up both sides of a reference.
CREATE INDEX IF NOT EXISTS idx_ledger_user_time
    ON ledger_entries (user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_ledger_reference
    ON ledger_entries (reference);

CREATE TABLE IF NOT EXISTS payments (
    payment_id      TEXT PRIMARY KEY,
    sender          TEXT NOT NULL REFERENCES users (user_id),
    recipient       TEXT NOT NULL REFERENCES users (user_id),
    amount          NUMERIC(19, 4) NOT NULL CHECK (amount > 0),
    note            TEXT NOT NULL DEFAULT '',
    status          TEXT NOT NULL DEFAULT 'completed'
                    CHECK (status IN ('completed', 'refunded', 'failed')),
    idempotency_key TEXT NOT NULL,
    review          BOOLEAN NOT NULL DEFAULT FALSE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (sender, idempotency_key)
);
-- Query optimization: daily volume and outcome reports group by day
-- and status; sender leaderboards group by sender.
CREATE INDEX IF NOT EXISTS idx_payments_created_status
    ON payments (created_at, status);
CREATE INDEX IF NOT EXISTS idx_payments_sender
    ON payments (sender, created_at);

CREATE TABLE IF NOT EXISTS money_requests (
    request_id TEXT PRIMARY KEY,
    requester  TEXT NOT NULL REFERENCES users (user_id),
    payer      TEXT NOT NULL REFERENCES users (user_id),
    amount     NUMERIC(19, 4) NOT NULL CHECK (amount > 0),
    note       TEXT NOT NULL DEFAULT '',
    status     TEXT NOT NULL DEFAULT 'pending'
               CHECK (status IN ('pending', 'paid', 'declined')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_requests_payer_status
    ON money_requests (payer, status);

CREATE TABLE IF NOT EXISTS platform_events (
    topic      TEXT NOT NULL,
    partition  INT NOT NULL,
    offset     BIGINT NOT NULL,
    event_key  TEXT NOT NULL,
    payload    JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (topic, partition, offset)
);

CREATE TABLE IF NOT EXISTS audit_trail (
    seq        BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    event      TEXT NOT NULL,
    details    JSONB NOT NULL,
    prev_hash  TEXT NOT NULL,
    entry_hash TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
