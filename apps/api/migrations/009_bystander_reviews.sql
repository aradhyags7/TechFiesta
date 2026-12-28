-- Forward-only migration 009: H-010 append-only bystander account review history.
-- Identity is (account_id, run_id); no assessment_id is introduced.
-- Never modifies case status or account state.

CREATE TABLE IF NOT EXISTS bystander_reviews (
    review_id TEXT PRIMARY KEY,
    schema_version TEXT NOT NULL DEFAULT '1.0.0' CHECK (schema_version = '1.0.0'),
    case_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    decision TEXT NOT NULL CHECK (
        decision IN ('bystander_confirmed', 'involvement_suspected', 'needs_more_evidence')
    ),
    reviewer_id TEXT NOT NULL,
    reviewed_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_bystander_reviews_case_run
    ON bystander_reviews (case_id, run_id, reviewed_at DESC);
