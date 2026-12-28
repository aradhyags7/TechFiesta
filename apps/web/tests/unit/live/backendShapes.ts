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

/** POST /simulations and GET /simulations/{run_id} (apps/api/.../routes/v1/runs_api.py): neither repeats the configuration. */
const runRow = (run_id: string) => ({ schema_version: "1.0.0", run_id, dataset_id: "SYN-D1", snapshot_id: `snap-${run_id}`, case_id: `CASE-${run_id}`, currency: "USD" });
export const runStarted = (run_id: string) => ({ ...runRow(run_id), status: "queued", request_id: "req-000000000002" });
export const runStatus = (run_id: string, status: "queued" | "running" | "completed" | "failed") => ({ ...runRow(run_id), status, created_at: "2026-01-01T10:00:00Z" });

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

/*
 * main at 48fddd0. Field for field as realtime/telemetry.py, read_queries.py and
 * the worker's intelligence_adapter.py build them. Descriptor names and values are
 * what packages/intelligence gives for its own spectra-aegis-inputs.json fixture.
 */
export const telemetryRow = (latency?: { p50: number; p95: number }) => ({
  schema_version: "1.0.0",
  measured_by: "stratum-api",
  window_start: "2026-01-15T00:00:00Z",
  window_end: "2026-01-15T00:05:00Z",
  events_sent: 1234,
  ...(latency && { latency_ms_p50: latency.p50, latency_ms_p95: latency.p95 }),
});

export const runContext = {
  engine: "stratum-cli",
  adapter_version: 4,
  platform: "Windows",
  python_version: "3.13.9",
  dataset_id: "SYN-D1",
  snapshot_id: "SYN-S1",
  currency: "INR",
};

export const DESCRIPTORS = [
  { name: "account_count", unit: "count", min: 0, max: null },
  { name: "density", unit: "ratio", min: 0, max: 1 },
  { name: "observed_gross_transfer_minor", unit: "minor_units", min: 0, max: null },
  { name: "attributed_boundary_retention_ratio", unit: "ratio", min: null, max: 1 },
];
export const fingerprintRow = (ring_id: string, vector: unknown[] = [3, 0.33, 625, 1], descriptors: unknown = DESCRIPTORS) => ({
  schema_version: "1.0.0",
  dataset_id: "SYN-D1",
  snapshot_id: "SYN-S1",
  run_id: "SYN-RUN1",
  currency: "INR",
  ring_id,
  descriptor_version: "genome-1",
  vector,
  descriptors,
  budget_exhausted: false,
  as_of: "2026-01-01T10:00:00Z",
});

export const bystanderRow = (account_id: string, coded = true) => ({
  schema_version: "1.0.0",
  account_id,
  run_id: "SYN-RUN1",
  evidence_ids: ["SYN-E1"],
  exposure_minor: 500,
  currency: "INR",
  review_required: true,
  ...(coded && {
    reasons: [{ code: "payers_outside_flow", text: "2 of 3 current payers outside this flow." }],
    uncertainties: [{ code: "forwarding_unknown", text: "No verified forwarding links. Forwarding is unknown." }],
    outlook: "possible_bystander",
  }),
});

const at = { schema_version: "1.0.0", dataset_id: "SYN-D1", snapshot_id: "SYN-S1" };
const activity = { currency: "INR", incoming_count: 2, incoming_amount_minor: 150_000, outgoing_count: 1, outgoing_amount_minor: 0 };
export const accountRow = (account_id: string) => ({ ...at, account_id });
export const accountDetail = (account_id: string) => ({
  ...at,
  as_of: "2026-01-01T10:00:00Z",
  account_id,
  risk_score: { score_id: "SYN-SC-1", model_version: "syn-model-1", score: 0.75, as_of: "2026-01-01T10:00:00Z" },
  account_role: { ring_id: "SYN-R1", role: "collector", confidence: 0.7 },
  activity_by_currency: [activity],
});
export const counterpartyRow = (account_id: string, counterparty_id: string) => ({ ...at, account_id, counterparty_id, ...activity });
