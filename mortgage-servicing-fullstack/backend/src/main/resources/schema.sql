-- PostgreSQL schema for mortgage loan servicing.
-- The demo service runs on an in-memory store; this DDL is the deployment schema
-- the JPA repository would target. Amounts are NUMERIC(19,2) — never float/double.
-- Indexes are chosen for the queries the service actually runs.

CREATE TABLE IF NOT EXISTS loans (
    id                  UUID PRIMARY KEY,
    borrower_name       TEXT NOT NULL,
    original_principal  NUMERIC(19,2) NOT NULL CHECK (original_principal > 0),
    remaining_principal NUMERIC(19,2) NOT NULL CHECK (remaining_principal >= 0),
    annual_rate_pct     NUMERIC(7,4) NOT NULL CHECK (annual_rate_pct >= 0),
    term_months         INT NOT NULL CHECK (term_months >= 12),
    start_date          DATE NOT NULL,
    escrow_monthly      NUMERIC(19,2) NOT NULL DEFAULT 0 CHECK (escrow_monthly >= 0),
    escrow_balance      NUMERIC(19,2) NOT NULL DEFAULT 0 CHECK (escrow_balance >= 0),
    last_payment_date   DATE,
    status              TEXT NOT NULL DEFAULT 'CURRENT'
                        CHECK (status IN ('CURRENT', 'DELINQUENT', 'PAID_OFF')),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS payments (
    id                        UUID PRIMARY KEY,
    loan_id                   UUID NOT NULL REFERENCES loans (id),
    amount                    NUMERIC(19,2) NOT NULL CHECK (amount > 0),
    payment_date              DATE NOT NULL,
    principal_portion         NUMERIC(19,2) NOT NULL,
    interest_portion          NUMERIC(19,2) NOT NULL,
    escrow_portion            NUMERIC(19,2) NOT NULL,
    idempotency_key           TEXT UNIQUE,
    remaining_principal_after NUMERIC(19,2) NOT NULL,
    created_at                TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Payment history for one loan, newest first (GET /api/loans/{id}/payments).
CREATE INDEX IF NOT EXISTS idx_payments_loan_date
    ON payments (loan_id, payment_date DESC);

-- Idempotency replay lookup (POST /api/loans/{id}/payments with a key).
CREATE INDEX IF NOT EXISTS idx_payments_idempotency_key
    ON payments (idempotency_key) WHERE idempotency_key IS NOT NULL;

-- Delinquency sweep: loans with no payment in the last 30 days.
CREATE INDEX IF NOT EXISTS idx_loans_delinquency
    ON loans (status, last_payment_date) WHERE status <> 'PAID_OFF';

-- Servicing queue: loans ordered by next payment due (start + months paid).
CREATE INDEX IF NOT EXISTS idx_loans_start_date ON loans (start_date);

-- Field Rewards: one account per field agent, points earned for completed
-- field activities and redeemed for rewards. The tier follows lifetime
-- points, so a redemption never drops the tier.
CREATE TABLE IF NOT EXISTS reward_accounts (
    id              UUID PRIMARY KEY,
    agent_id        TEXT NOT NULL UNIQUE,
    display_name    TEXT NOT NULL,
    points_balance  BIGINT NOT NULL DEFAULT 0 CHECK (points_balance >= 0),
    lifetime_points BIGINT NOT NULL DEFAULT 0 CHECK (lifetime_points >= 0),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS reward_ledger_entries (
    id             UUID PRIMARY KEY,
    account_id     UUID NOT NULL REFERENCES reward_accounts (id),
    entry_type     TEXT NOT NULL CHECK (entry_type IN ('EARN', 'REDEEM')),
    points         BIGINT NOT NULL CHECK (points > 0),
    label          TEXT NOT NULL,
    balance_after  BIGINT NOT NULL CHECK (balance_after >= 0),
    idempotency_key TEXT UNIQUE,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Ledger for one account, newest first (GET /api/rewards/accounts/{id}).
CREATE INDEX IF NOT EXISTS idx_reward_ledger_account_date
    ON reward_ledger_entries (account_id, created_at DESC);

-- Idempotency replay lookup (POST /api/rewards/accounts/{id}/earn with a key).
CREATE INDEX IF NOT EXISTS idx_reward_ledger_idempotency_key
    ON reward_ledger_entries (idempotency_key) WHERE idempotency_key IS NOT NULL;

-- Rewards summary: accounts grouped by tier (GET /api/rewards/summary).
CREATE INDEX IF NOT EXISTS idx_reward_accounts_lifetime
    ON reward_accounts (lifetime_points);

