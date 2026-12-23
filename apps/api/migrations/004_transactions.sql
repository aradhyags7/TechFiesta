-- Migration 004: Canonical domain/transaction v1 persistence for live API reads.
-- Stores real point-in-time transfer records keyed by (dataset_id, transaction_id)
-- for idempotent streaming ingestion and deterministic keyset pagination.

CREATE TABLE IF NOT EXISTS transactions (
    dataset_id TEXT NOT NULL,
    transaction_id TEXT NOT NULL,
    source_account_id TEXT NOT NULL,
    destination_account_id TEXT NOT NULL,
    amount_minor INTEGER NOT NULL CHECK (amount_minor >= 1),
    currency TEXT NOT NULL CHECK (length(currency) = 3),
    timestamp TEXT NOT NULL,
    channel TEXT,
    schema_version TEXT NOT NULL DEFAULT '1.0.0' CHECK (schema_version = '1.0.0'),
    PRIMARY KEY (dataset_id, transaction_id),
    FOREIGN KEY (dataset_id) REFERENCES datasets (dataset_id)
);

CREATE INDEX IF NOT EXISTS idx_tx_dataset_ts
    ON transactions (dataset_id, timestamp, transaction_id);

CREATE INDEX IF NOT EXISTS idx_tx_dataset_src
    ON transactions (dataset_id, source_account_id, timestamp);

CREATE INDEX IF NOT EXISTS idx_tx_dataset_dst
    ON transactions (dataset_id, destination_account_id, timestamp);
