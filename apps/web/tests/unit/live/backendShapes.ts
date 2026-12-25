/**
 * Responses shaped exactly as origin/backend f315b10 builds them
 * (database/repositories/read_queries.py, routes/v1/*.py). Synthetic IDs only.
 * Extra fields and missing ones are kept as the backend sends them: the tests
 * check that the workstation drops the first and reports the second.
 */
export const page = (items: unknown[], next_cursor: string | null = null) => ({ schema_version: "1.0.0", items, next_cursor });

export const caseRow = (case_id: string, run_id?: string) => ({
  schema_version: "1.0.0",
  case_id,
  ring_ids: ["SYN-R1"],
  evidence_ids: ["SYN-E1"],
  status: "open",
  ...(run_id && { run_id }),
});

/** dict(row) of the snapshots table: no schema_version, no graph_id. */
export const snapshotRow = (snapshot_id: string, as_of = "2026-01-01T10:00:00Z") => ({ dataset_id: "SYN-D1", snapshot_id, as_of, currency: "INR" });

export const ringRow = (ring_id: string, snapshot_id: string, score = 0.8) => ({
  schema_version: "1.0.0",
  dataset_id: "SYN-D1",
  snapshot_id,
  run_id: "SYN-RUN1",
  currency: "INR",
  ring_id,
  account_ids: ["SYN-A1", "SYN-A2"],
  score,
});

/** dict(row) of account_roles: no schema_version. */
export const roleRow = (account_id: string) => ({
  dataset_id: "SYN-D1",
  snapshot_id: "SYN-S1",
  run_id: "SYN-RUN1",
  currency: "INR",
  ring_id: "SYN-R1",
  account_id,
  role: "collector",
  confidence: 0.7,
});

export const scorePresent = (account_id: string, score = 0.6) => ({
  schema_version: "1.0.0",
  score_id: `SYN-SC-${account_id}`,
  dataset_id: "SYN-D1",
  snapshot_id: "SYN-S1",
  run_id: "SYN-RUN1",
  currency: "INR",
  account_id,
  model_version: "syn-model-1",
  score,
  as_of: "2026-01-01T10:00:00Z",
  status: "present",
});
export const scoreMissing = (account_id: string, as_of: string) => ({ dataset_id: "SYN-D1", account_id, as_of, status: "missing", score: null });

export const afceWrapper = (run_id: string, withMetrics = true) => ({
  schema_version: "1.0.0",
  run_id,
  dataset_id: "SYN-D1",
  snapshot_id: "SYN-S1",
  currency: "INR",
  result: { allocation_ids: ["SYN-AL1"], evidence_ids: ["SYN-E1"], budget_exhausted: false, lineage_ring_ids: ["SYN-R1"] },
  metrics: withMetrics ? { explored: 120, pruned: 30, elapsed_ms: 45 } : null,
  bystander_assessments: [{ account_id: "SYN-A9", evidence_ids: ["SYN-E1"], exposure_minor: 5000, currency: "INR", review_required: true }],
});

export const evidenceRow = (evidence_id: string) => ({
  schema_version: "1.0.0",
  dataset_id: "SYN-D1",
  snapshot_id: "SYN-S1",
  run_id: "SYN-RUN1",
  currency: "INR",
  evidence_source: "afce",
  evidence_id,
  transaction_ids: ["SYN-T1"],
  observed_at: "2026-01-01T10:00:00Z",
});

export const timelineRow = (snapshot_id: string, run_id = "SYN-RUN1") => ({
  schema_version: "1.0.0",
  dataset_id: "SYN-D1",
  snapshot_id,
  run_id,
  ring_id: "SYN-R1",
  snapshot_ids: ["SYN-S0", snapshot_id],
});

export const linkRow = (link_id: string) => ({
  schema_version: "1.0.0",
  link_id,
  dataset_id: "SYN-D1",
  snapshot_id: "SYN-S1",
  run_id: "SYN-RUN1",
  source_ring_id: "SYN-R1",
  target_ring_id: "SYN-R2",
  kind: "shared_identifier",
  evidence_ids: ["SYN-E1"],
});

/** list_operations() on main (dcdbe73): read_queries.py. */
export const operationRow = (operation_id: string, ring_ids = ["SYN-R1", "SYN-R2"]) => ({
  schema_version: "1.0.0",
  operation_id,
  dataset_id: "SYN-D1",
  snapshot_id: "SYN-S1",
  run_id: "SYN-RUN1",
  ring_ids,
  evidence_ids: ["SYN-E1"],
});

/**
 * AFCE job replies on main (dcdbe73), routes/v1/afce_api.py: submit() adds a
 * request_id; get_status() sends a whole common/error with "failed".
 */
export const afceJobQueued = (run_id: string) => ({ schema_version: "1.0.0", run_id, status: "queued", request_id: "req-000000000001" });
export const afceJobStatus = (run_id: string, status: "queued" | "running" | "completed" | "failed", message?: string) => ({
  schema_version: "1.0.0",
  run_id,
  status,
  ...(status === "failed" && {
    error: { schema_version: "1.0.0", code: "analysis_failed", message: message ?? "The analysis run failed.", request_id: "req-000000000002" },
  }),
});

export const auditEvent = (case_id: string) => ({
  schema_version: "1.0.0",
  event_id: "aud-0001",
  case_id,
  actor_id: "SYN-REVIEWER",
  action: "feedback.approve",
  timestamp: "2026-01-01T10:05:00Z",
});

export const apiError = (code: string, message: string) => ({ schema_version: "1.0.0", code, message });

/** A transaction payload that fits domain/transaction. */
export const txPayload = (transaction_id: string, timestamp: string) => ({
  schema_version: "1.0.0",
  transaction_id,
  source_account_id: "SYN-A1",
  destination_account_id: "SYN-A2",
  amount_minor: 125000,
  currency: "INR",
  timestamp,
  dataset_id: "SYN-D1",
});

/** One SSE frame as format_sse_event writes it: the envelope is the data. */
export function sseFrame(e: { event_id: string; event_type?: string; generation?: number; occurred_at: string; run_id?: string; payload: unknown }) {
  const env = {
    schema_version: "1.0.0",
    event_id: e.event_id,
    event_type: e.event_type ?? "transactions.ingested",
    generation: e.generation ?? 1,
    subject: "SYN-subject",
    occurred_at: e.occurred_at,
    run_id: e.run_id ?? "SYN-RUN1",
    payload: e.payload,
  };
  return `id: ${env.event_id}\nevent: ${env.event_type}\ndata: ${JSON.stringify(env)}\n\n`;
}

export const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
