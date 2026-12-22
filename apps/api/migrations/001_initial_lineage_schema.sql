-- STRATUM Database & Lineage Persistence Schema (v1)
-- Enforces enclosing (dataset_id, snapshot_id, run_id, currency) lineage context.

CREATE TABLE IF NOT EXISTS schema_migrations (
    version TEXT PRIMARY KEY,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS datasets (
    dataset_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS snapshots (
    dataset_id TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    as_of TEXT NOT NULL,
    currency TEXT NOT NULL CHECK (length(currency) = 3),
    PRIMARY KEY (dataset_id, snapshot_id),
    FOREIGN KEY (dataset_id) REFERENCES datasets (dataset_id)
);

CREATE TABLE IF NOT EXISTS investigation_runs (
    run_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    currency TEXT NOT NULL CHECK (length(currency) = 3),
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (dataset_id, snapshot_id) REFERENCES snapshots (dataset_id, snapshot_id)
);

CREATE TABLE IF NOT EXISTS cases (
    case_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL,
    status TEXT NOT NULL,
    current_run_id TEXT NULL,
    ring_ids_json TEXT NOT NULL,
    evidence_ids_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (dataset_id) REFERENCES datasets (dataset_id),
    FOREIGN KEY (current_run_id) REFERENCES investigation_runs (run_id)
);

CREATE TABLE IF NOT EXISTS case_runs (
    case_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    is_current INTEGER NOT NULL CHECK (is_current IN (0, 1)),
    linked_at TEXT NOT NULL,
    PRIMARY KEY (case_id, run_id),
    FOREIGN KEY (case_id) REFERENCES cases (case_id),
    FOREIGN KEY (run_id) REFERENCES investigation_runs (run_id)
);

CREATE TABLE IF NOT EXISTS risk_scores (
    score_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    currency TEXT NOT NULL CHECK (length(currency) = 3),
    account_id TEXT NOT NULL,
    model_version TEXT NOT NULL,
    score REAL NOT NULL CHECK (score >= 0.0 AND score <= 1.0),
    as_of TEXT NOT NULL,
    FOREIGN KEY (dataset_id, snapshot_id) REFERENCES snapshots (dataset_id, snapshot_id),
    FOREIGN KEY (run_id) REFERENCES investigation_runs (run_id),
    UNIQUE (dataset_id, snapshot_id, run_id, currency, model_version, account_id, as_of)
);

CREATE INDEX IF NOT EXISTS idx_risk_scores_account_as_of
    ON risk_scores (dataset_id, account_id, as_of DESC);

CREATE TABLE IF NOT EXISTS inference_results (
    dataset_id TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    currency TEXT NOT NULL CHECK (length(currency) = 3),
    model_version TEXT NOT NULL,
    score_ids_json TEXT NOT NULL,
    PRIMARY KEY (dataset_id, snapshot_id, run_id, model_version),
    FOREIGN KEY (dataset_id, snapshot_id) REFERENCES snapshots (dataset_id, snapshot_id),
    FOREIGN KEY (run_id) REFERENCES investigation_runs (run_id)
);

CREATE TABLE IF NOT EXISTS embeddings (
    dataset_id TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    currency TEXT NOT NULL CHECK (length(currency) = 3),
    model_version TEXT NOT NULL,
    account_id TEXT NOT NULL,
    vector_json TEXT NOT NULL,
    PRIMARY KEY (dataset_id, snapshot_id, run_id, currency, model_version, account_id),
    FOREIGN KEY (dataset_id, snapshot_id) REFERENCES snapshots (dataset_id, snapshot_id),
    FOREIGN KEY (run_id) REFERENCES investigation_runs (run_id)
);

CREATE TABLE IF NOT EXISTS candidate_rings (
    dataset_id TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    currency TEXT NOT NULL CHECK (length(currency) = 3),
    ring_id TEXT NOT NULL,
    account_ids_json TEXT NOT NULL,
    score REAL NOT NULL CHECK (score >= 0.0 AND score <= 1.0),
    PRIMARY KEY (dataset_id, snapshot_id, run_id, ring_id),
    FOREIGN KEY (dataset_id, snapshot_id) REFERENCES snapshots (dataset_id, snapshot_id),
    FOREIGN KEY (run_id) REFERENCES investigation_runs (run_id)
);

CREATE TABLE IF NOT EXISTS account_roles (
    dataset_id TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    currency TEXT NOT NULL CHECK (length(currency) = 3),
    ring_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN (
        'collector', 'distributor', 'pass_through', 'consolidator',
        'exit', 'coordinator', 'bystander', 'unknown'
    )),
    confidence REAL NOT NULL CHECK (confidence >= 0.0 AND confidence <= 1.0),
    PRIMARY KEY (dataset_id, snapshot_id, run_id, ring_id, account_id),
    FOREIGN KEY (dataset_id, snapshot_id) REFERENCES snapshots (dataset_id, snapshot_id),
    FOREIGN KEY (run_id) REFERENCES investigation_runs (run_id)
);

CREATE TABLE IF NOT EXISTS afce_requests (
    run_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    currency TEXT NOT NULL CHECK (length(currency) = 3),
    ring_id TEXT NOT NULL,
    seed_transaction_ids_json TEXT NOT NULL,
    max_states INTEGER NOT NULL CHECK (max_states >= 1),
    FOREIGN KEY (dataset_id, snapshot_id) REFERENCES snapshots (dataset_id, snapshot_id),
    FOREIGN KEY (run_id) REFERENCES investigation_runs (run_id)
);

CREATE TABLE IF NOT EXISTS afce_results (
    run_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    currency TEXT NOT NULL CHECK (length(currency) = 3),
    allocation_ids_json TEXT NOT NULL,
    evidence_ids_json TEXT NOT NULL,
    budget_exhausted INTEGER NOT NULL CHECK (budget_exhausted IN (0, 1)),
    lineage_ring_ids_json TEXT NOT NULL,
    FOREIGN KEY (dataset_id, snapshot_id) REFERENCES snapshots (dataset_id, snapshot_id),
    FOREIGN KEY (run_id) REFERENCES investigation_runs (run_id)
);

CREATE TABLE IF NOT EXISTS search_metrics (
    run_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    currency TEXT NOT NULL CHECK (length(currency) = 3),
    explored INTEGER NOT NULL CHECK (explored >= 0),
    pruned INTEGER NOT NULL CHECK (pruned >= 0),
    elapsed_ms INTEGER NOT NULL CHECK (elapsed_ms >= 0),
    FOREIGN KEY (dataset_id, snapshot_id) REFERENCES snapshots (dataset_id, snapshot_id),
    FOREIGN KEY (run_id) REFERENCES investigation_runs (run_id)
);

CREATE TABLE IF NOT EXISTS evidence_records (
    dataset_id TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    currency TEXT NOT NULL CHECK (length(currency) = 3),
    evidence_source TEXT NOT NULL CHECK (evidence_source IN ('afce_evidence', 'identifier_associations')),
    evidence_id TEXT NOT NULL,
    transaction_ids_json TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    PRIMARY KEY (dataset_id, snapshot_id, run_id, evidence_source, evidence_id),
    FOREIGN KEY (dataset_id, snapshot_id) REFERENCES snapshots (dataset_id, snapshot_id),
    FOREIGN KEY (run_id) REFERENCES investigation_runs (run_id)
);

CREATE TABLE IF NOT EXISTS operations (
    dataset_id TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    currency TEXT NOT NULL CHECK (length(currency) = 3),
    operation_id TEXT NOT NULL,
    ring_ids_json TEXT NOT NULL,
    evidence_ids_json TEXT NOT NULL,
    PRIMARY KEY (dataset_id, snapshot_id, run_id, operation_id),
    FOREIGN KEY (dataset_id, snapshot_id) REFERENCES snapshots (dataset_id, snapshot_id),
    FOREIGN KEY (run_id) REFERENCES investigation_runs (run_id)
);

CREATE TABLE IF NOT EXISTS network_links (
    link_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    currency TEXT NOT NULL CHECK (length(currency) = 3),
    source_ring_id TEXT NOT NULL,
    target_ring_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('observed_transfer', 'shared_identifier', 'similarity')),
    evidence_ids_json TEXT NOT NULL,
    FOREIGN KEY (dataset_id, snapshot_id) REFERENCES snapshots (dataset_id, snapshot_id),
    FOREIGN KEY (run_id) REFERENCES investigation_runs (run_id)
);

CREATE TABLE IF NOT EXISTS timelines (
    dataset_id TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    currency TEXT NOT NULL CHECK (length(currency) = 3),
    ring_id TEXT NOT NULL,
    snapshot_ids_json TEXT NOT NULL,
    PRIMARY KEY (dataset_id, snapshot_id, run_id, ring_id),
    FOREIGN KEY (dataset_id, snapshot_id) REFERENCES snapshots (dataset_id, snapshot_id),
    FOREIGN KEY (run_id) REFERENCES investigation_runs (run_id)
);

CREATE TABLE IF NOT EXISTS bystander_assessments (
    dataset_id TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    currency TEXT NOT NULL CHECK (length(currency) = 3),
    account_id TEXT NOT NULL,
    evidence_ids_json TEXT NOT NULL,
    exposure_minor INTEGER NOT NULL CHECK (exposure_minor >= 0),
    review_required INTEGER NOT NULL CHECK (review_required = 1),
    PRIMARY KEY (dataset_id, snapshot_id, run_id, account_id),
    FOREIGN KEY (dataset_id, snapshot_id) REFERENCES snapshots (dataset_id, snapshot_id),
    FOREIGN KEY (run_id) REFERENCES investigation_runs (run_id)
);

CREATE TABLE IF NOT EXISTS feedback (
    feedback_id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('approve', 'clear')),
    reviewer_id TEXT NOT NULL,
    reviewed_at TEXT NOT NULL,
    FOREIGN KEY (case_id) REFERENCES cases (case_id)
);

CREATE TABLE IF NOT EXISTS audit_events (
    event_id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    action TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    FOREIGN KEY (case_id) REFERENCES cases (case_id)
);

CREATE INDEX IF NOT EXISTS idx_cases_created_id
    ON cases (created_at DESC, case_id DESC);
