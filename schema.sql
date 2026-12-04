-- Enterprise AI Agent Platform — PostgreSQL schema (production DDL).
-- The demo runs the same table shapes on SQLite (see store.py and
-- connectors.py); this file is the schema a real PostgreSQL deployment
-- would apply, including the holdings table the DatabaseConnector mirrors.

CREATE TABLE IF NOT EXISTS agents (
    agent_id     TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    owner        TEXT NOT NULL,
    tenant       TEXT NOT NULL,
    status       TEXT NOT NULL CHECK (status IN ('draft', 'testing', 'deployed', 'retired')),
    version      INTEGER NOT NULL DEFAULT 1,
    system_prompt TEXT NOT NULL,
    tool_names   TEXT NOT NULL,          -- JSON array
    model        TEXT NOT NULL DEFAULT 'deterministic-demo',
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_agents_tenant ON agents (tenant);

CREATE TABLE IF NOT EXISTS workflows (
    workflow_id  TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    owner        TEXT NOT NULL,
    tenant       TEXT NOT NULL,
    status       TEXT NOT NULL CHECK (status IN ('draft', 'active', 'retired')),
    steps        JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS runs (
    run_id       TEXT PRIMARY KEY,
    kind         TEXT NOT NULL CHECK (kind IN ('agent', 'workflow')),
    target_id    TEXT NOT NULL,
    tenant       TEXT NOT NULL,
    status       TEXT NOT NULL,
    answer       TEXT NOT NULL DEFAULT '',
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_runs_tenant ON runs (tenant);

CREATE TABLE IF NOT EXISTS run_steps (
    run_id       TEXT NOT NULL REFERENCES runs (run_id),
    step_name    TEXT NOT NULL,
    status       TEXT NOT NULL,
    output       TEXT NOT NULL DEFAULT '',
    attempts     INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (run_id, step_name)
);

CREATE TABLE IF NOT EXISTS holdings (
    ticker       TEXT PRIMARY KEY,
    shares       INTEGER NOT NULL CHECK (shares >= 0),
    price        NUMERIC(12, 2) NOT NULL CHECK (price >= 0),
    sector       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS memory_turns (
    id           BIGSERIAL PRIMARY KEY,
    agent_id     TEXT NOT NULL,
    tenant       TEXT NOT NULL,
    role         TEXT NOT NULL,
    text         TEXT NOT NULL,
    seq          BIGINT NOT NULL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_memory_agent_tenant ON memory_turns (agent_id, tenant);

CREATE TABLE IF NOT EXISTS tool_audit (
    id           BIGSERIAL PRIMARY KEY,
    tool         TEXT NOT NULL,
    scopes       TEXT NOT NULL,
    allowed      BOOLEAN NOT NULL,
    missing      TEXT NOT NULL DEFAULT '',
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
