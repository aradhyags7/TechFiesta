# Proposed API boundary

All routes are planned under /api/v1. No endpoints are live.

| Operation | Input | Result |
|---|---|---|
| POST /analysis/afce | engine/afce-request | 202 with run_id |
| GET /analysis/afce/{run_id} | Run ID | engine/afce-result when complete |
| POST /simulations | simulation/configuration | 202 with scenario_id |
| GET /cases/{case_id} | Case ID | investigation/case |
| GET /cases/{case_id}/report | Case ID | investigation/report |
| POST /cases/{case_id}/feedback | investigation/feedback | investigation/audit-event |

Use common/error for failures. Reject conflicting reuse of IDs. Distinguish missing data from a zero score.