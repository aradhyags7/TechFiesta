-- Migration 005: Persist canonical AFCE flow allocation rows alongside afce_results.
-- Keyed by (dataset_id, snapshot_id, run_id, allocation_id) for retry idempotency.

CREATE TABLE IF NOT EXISTS afce_allocations (
    dataset_id TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    currency TEXT NOT NULL CHECK (length(currency) = 3),
    allocation_id TEXT NOT NULL,
    transaction_id TEXT,
    observed_minor INTEGER,
    attributed_minor INTEGER,
    allocation_json TEXT NOT NULL,
    PRIMARY KEY (dataset_id, snapshot_id, run_id, allocation_id),
    FOREIGN KEY (dataset_id, snapshot_id) REFERENCES snapshots (dataset_id, snapshot_id),
    FOREIGN KEY (run_id) REFERENCES investigation_runs (run_id)
);

CREATE INDEX IF NOT EXISTS idx_afce_alloc_run
    ON afce_allocations (run_id, allocation_id);
