/**
 * Backend-only contract types: FROM origin/backend, NOT ON MAIN YET.
 *
 * Read with `git show` from origin/backend at commit f315b10
 * ("feat(runtime): wire worker publisher, live SSE tailing, and unified WSGI app"):
 *   contracts/schemas/v1/events/envelope.schema.json
 *   contracts/schemas/v1/investigation/case.schema.json      (optional run_id)
 *   contracts/schemas/v1/investigation/feedback.schema.json  (decision: approve | clear)
 *   contracts/schemas/v1/common/paginated-response.schema.json
 *
 * src/api/generated/contracts.ts mirrors the schemas on this branch and stays
 * unchanged. When these schemas reach main, move them there and delete this file.
 */
import type { AfceRequest, ApiError, Case, EventSubject } from "./generated/contracts";

export const BACKEND_CONTRACTS_COMMIT = "f315b10";

/** events/envelope. `event_type` is the channel; `subject` is free text (for example a run ID). */
export interface BackendEventEnvelope {
  schema_version: "1.0.0";
  event_id: string;
  event_type: EventSubject;
  /** >= 1. A fresh replay or seek on the server starts a new one. */
  generation: number;
  subject: string;
  occurred_at: string;
  run_id: string;
  /** Per-channel payload schemas are not defined yet. */
  payload: Record<string, unknown>;
}

/** investigation/case with the optional current AFCE run (answers H-001). */
export interface BackendCase extends Case {
  run_id?: string;
}

/** investigation/feedback.decision (answers H-005). */
export const FEEDBACK_DECISIONS = ["approve", "clear"] as const;
export type FeedbackDecision = (typeof FEEDBACK_DECISIONS)[number];

/**
 * AFCE jobs, as main's API (dcdbe73) answers them, not in contracts/ yet
 * (apps/api/src/stratum_api/routes/v1/afce_api.py; answers H-009):
 * POST /analysis/afce answers 202 with `queued` (or the run's current status
 * when the same request is sent again), and GET /analysis/afce/{run_id} answers
 * 202 `queued` | `running` or 200 `completed` | `failed`, a failed run with a
 * common/error. A run with a stored result answers with the result instead.
 */
export const AFCE_JOB_STATUSES = ["queued", "running", "completed", "failed"] as const;
export type AfceJobStatusValue = (typeof AFCE_JOB_STATUSES)[number];

export interface BackendAfceJobStatus {
  schema_version: "1.0.0";
  run_id: string;
  status: AfceJobStatusValue;
  /** Sent with `failed`. */
  error?: ApiError;
}

/**
 * engine/afce-request plus `dataset_id`. The schema does not allow it, but
 * POST /analysis/afce accepts it, and the worker refuses a run whose dataset
 * does not match its snapshot (apps/worker/.../pipeline/runner.py). H-019.
 */
export interface BackendAfceRequest extends AfceRequest {
  dataset_id?: string;
}

/** common/paginated-response. */
export interface PaginatedResponse<T> {
  schema_version: "1.0.0";
  items: T[];
  next_cursor: string | null;
}
