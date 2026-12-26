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
import type { AccountRoleKind, AfceRequest, ApiError, BystanderAssessment, Case, EventSubject, Fingerprint } from "./generated/contracts";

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

/*
 * Shapes main's API serves at 48fddd0 that contracts/ does not publish yet. Each
 * is read from the route or repository code named beside it, never guessed; the
 * workstation checks them in liveChecks.ts like the v1 records. H-019 lists them
 * for their owners.
 */

/**
 * GET /telemetry (apps/api/src/stratum_api/realtime/telemetry.py), the shape
 * H-015 suggested. The latencies are the API's own request handling times (the
 * event stream excluded), sent only once some were measured; events_sent counts
 * the rows of the API's event log between window_start and window_end.
 */
export interface BackendTelemetry {
  schema_version: "1.0.0";
  measured_by: string;
  window_start: string;
  window_end: string;
  events_sent: number;
  latency_ms_p50?: number;
  latency_ms_p95?: number;
}

/**
 * One vector position as the worker describes it (pipeline/intelligence_adapter.py,
 * from packages/intelligence genome/layout.py): name, raw unit, and the bounds of
 * the raw value, null when unbounded.
 */
export interface BackendDescriptor {
  name: string;
  unit: string;
  min: number | null;
  max: number | null;
}

/** GET /fingerprints: intelligence/fingerprint plus `descriptors`, one per vector position. */
export interface BackendFingerprint extends Fingerprint {
  descriptors?: BackendDescriptor[];
}

/** A coded Aegis indicator (packages/intelligence aegis/assessment.py, AssessmentIndicator). */
export interface BackendIndicator {
  code: string;
  text: string;
}

export const AEGIS_OUTLOOKS = ["possible_participant", "possible_bystander", "uncertain"] as const;
export type AegisOutlook = (typeof AEGIS_OUTLOOKS)[number];

/**
 * intelligence/bystander-assessment plus the coded review explanation stored for
 * the account in the run (read_queries.py get_afce_analysis, bystander_reasons).
 * All three are absent when the worker stored none.
 */
export interface BackendBystanderAssessment extends BystanderAssessment {
  outlook?: AegisOutlook;
  reasons?: BackendIndicator[];
  uncertainties?: BackendIndicator[];
}

/**
 * `run_context` on GET /analysis/afce/{run_id} (read_queries.py). The API builds
 * it when the run is read: platform and python_version describe the API's host
 * at that moment, not where the search ran, and no budget or settings are sent.
 */
export interface BackendRunContext {
  engine: string;
  adapter_version: number;
  platform: string;
  python_version: string;
  dataset_id: string;
  snapshot_id: string;
  currency: string;
}

/** GET /accounts?dataset_id&snapshot_id: accounts with a transfer at or before the snapshot. */
export interface BackendAccount {
  schema_version: "1.0.0";
  dataset_id: string;
  snapshot_id: string;
  account_id: string;
}

/** Transfer counts and amounts in one currency, as the API totals them. */
export interface BackendActivity {
  currency: string;
  incoming_count: number;
  incoming_amount_minor: number;
  outgoing_count: number;
  outgoing_amount_minor: number;
}

/** GET /accounts/{account_id}: the stored score and role at the snapshot, and the API's totals. */
export interface BackendAccountDetail {
  schema_version: "1.0.0";
  dataset_id: string;
  snapshot_id: string;
  as_of: string;
  account_id: string;
  /** null: no score stored for this account at this snapshot. */
  risk_score: { score_id: string; model_version: string; score: number; as_of: string } | null;
  /** null: no role stored. The API sends one row even when there are several. */
  account_role: { ring_id: string; role: AccountRoleKind; confidence: number } | null;
  activity_by_currency: BackendActivity[];
}

/** GET /accounts/{account_id}/counterparties: one row per counterparty and currency. */
export interface BackendCounterparty extends BackendActivity {
  schema_version: "1.0.0";
  dataset_id: string;
  snapshot_id: string;
  account_id: string;
  counterparty_id: string;
}

/** One page of a paginated route, as the workstation passes it on. */
export interface Page<T> {
  items: T[];
  nextCursor: string | null;
}
