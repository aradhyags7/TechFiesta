-- STRATUM Durable Worker Jobs, Lifecycle Transitions, and Results (v1)

CREATE TABLE IF NOT EXISTS worker_jobs (
    job_id TEXT PRIMARY KEY,
    request_json TEXT NOT NULL,
    payload_sha256 TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('accepted', 'running', 'succeeded', 'failed')),
    result_ref TEXT NULL,
    error_message TEXT NULL,
    attempt_count INTEGER NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS worker_job_transitions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL,
    from_state TEXT NULL,
    to_state TEXT NOT NULL CHECK (to_state IN ('accepted', 'running', 'succeeded', 'failed')),
    error_message TEXT NULL,
    transitioned_at TEXT NOT NULL,
    FOREIGN KEY (job_id) REFERENCES worker_jobs (job_id)
);

CREATE INDEX IF NOT EXISTS idx_worker_job_transitions_job
    ON worker_job_transitions (job_id, id ASC);

CREATE TABLE IF NOT EXISTS worker_results (
    result_ref TEXT PRIMARY KEY,
    job_id TEXT NOT NULL UNIQUE,
    run_id TEXT NOT NULL,
    dataset_id TEXT NOT NULL,
    dataset_version TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (job_id) REFERENCES worker_jobs (job_id)
);
