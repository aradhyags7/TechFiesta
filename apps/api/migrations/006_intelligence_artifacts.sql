-- Migration 006: Persist Genome fingerprints, Chronos emergence records,
-- and coded Aegis bystander reasons without altering existing v1 tables.

CREATE TABLE IF NOT EXISTS fingerprints (
    dataset_id TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    currency TEXT NOT NULL,
    ring_id TEXT NOT NULL,
    descriptor_version TEXT NOT NULL,
    vector_json TEXT NOT NULL,
    descriptors_json TEXT NOT NULL,
    budget_exhausted INTEGER NOT NULL DEFAULT 0,
    as_of TEXT NOT NULL,
    PRIMARY KEY (dataset_id, snapshot_id, run_id, ring_id)
);

CREATE TABLE IF NOT EXISTS emergence_records (
    dataset_id TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    currency TEXT NOT NULL,
    ring_id TEXT NOT NULL,
    first_seen_at TEXT NOT NULL,
    snapshot_ids_json TEXT NOT NULL,
    details_json TEXT NOT NULL,
    PRIMARY KEY (dataset_id, snapshot_id, run_id, ring_id)
);

CREATE TABLE IF NOT EXISTS bystander_reasons (
    dataset_id TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    currency TEXT NOT NULL,
    account_id TEXT NOT NULL,
    outlook TEXT,
    reasons_json TEXT NOT NULL,
    uncertainties_json TEXT NOT NULL,
    PRIMARY KEY (dataset_id, snapshot_id, run_id, account_id)
);
