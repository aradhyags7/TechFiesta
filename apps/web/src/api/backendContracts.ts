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
import type { Case, EventSubject } from "./generated/contracts";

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

/** common/paginated-response. */
export interface PaginatedResponse<T> {
  schema_version: "1.0.0";
  items: T[];
  next_cursor: string | null;
}
