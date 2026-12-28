-- Forward-only migration: add nullable snapshot_id to transactions for
-- snapshot-specific isolation of synthetic simulation transactions.
-- Existing AMLSim rows keep snapshot_id = NULL and are never rewritten.

ALTER TABLE transactions ADD COLUMN snapshot_id TEXT;

CREATE INDEX IF NOT EXISTS idx_tx_dataset_snapshot
    ON transactions (dataset_id, snapshot_id, timestamp, transaction_id);
