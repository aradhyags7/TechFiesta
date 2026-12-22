-- STRATUM Append-Only Event Log and Replay Generations (v1)

CREATE TABLE IF NOT EXISTS event_generations (
    generation INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS event_log (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT NOT NULL UNIQUE,
    schema_version TEXT NOT NULL CHECK (schema_version = '1.0.0'),
    event_type TEXT NOT NULL CHECK (event_type IN (
        'transactions.ingested',
        'networks.candidate',
        'analysis.completed',
        'investigations.created'
    )),
    generation INTEGER NOT NULL CHECK (generation >= 1),
    subject TEXT NOT NULL CHECK (length(subject) >= 1),
    occurred_at TEXT NOT NULL,
    run_id TEXT NOT NULL CHECK (length(run_id) >= 1),
    payload_json TEXT NOT NULL,
    FOREIGN KEY (generation) REFERENCES event_generations (generation)
);

CREATE INDEX IF NOT EXISTS idx_event_log_generation_seq
    ON event_log (generation, seq ASC);
