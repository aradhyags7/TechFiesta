# Proposed API boundary

All routes are planned under `/api/v1`. No endpoints are live.

| Operation | Input | Result |
|---|---|---|
| POST /analysis/afce | engine/afce-request | 202 with run_id |
| GET /analysis/afce/{run_id} | Run ID | engine/afce-result when complete |
| POST /simulations | simulation/configuration | 202 with scenario_id |
| GET /cases | common/pagination | common/paginated-response of investigation/case |
| GET /cases/{case_id} | Case ID | investigation/case |
| GET /cases/{case_id}/report | Case ID | investigation/report |
| POST /cases/{case_id}/feedback | investigation/feedback | investigation/audit-event |

Use `common/error` for failures. Reject conflicting reuse of IDs. Distinguish missing data from a zero score.

## Contract Freeze Notes (Phase 1)

- **Case / Run (H-001):** `investigation/case` carries an optional `run_id` identifying the current AFCE run. Historical run relationships will be tracked in the API database (`case_runs`).
- **Historical Risk Scores (H-004):** `ml/risk-score` remains unchanged. Persistence must retain historical scores, preserve enclosing `dataset_id`, `snapshot_id`, `run_id`, and `currency`, keep `score_id` unique, support queries by `account_id` and `as_of`, and distinguish missing scores from `0.0`.
- **Review Decisions (H-005):** `investigation/feedback.decision` is constrained to `approve` or `clear`. The API must derive `reviewer_id` from authenticated context rather than trusting client input. `approve`/`clear` decisions record an `investigation/audit-event` and do **not** automatically freeze accounts. `investigation/case.status` remains unconstrained until authoritative status values are finalized.
- **Pagination (H-006):** List endpoints use cursor-based pagination with `limit` (enforced server-side maximum), opaque `cursor`, `items`, and nullable `next_cursor`. Case lists are ordered stably by `(created_at DESC, case_id DESC)`.
