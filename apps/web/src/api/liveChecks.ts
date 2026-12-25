/**
 * Checks API responses against the v1 contracts before the workstation uses them.
 * Extra fields are accepted and dropped, so views only ever see contract fields.
 * A missing or malformed required field fails the check and is named; nothing is
 * ever filled in.
 */
import { ACCOUNT_ROLES } from "./generated/contracts";
import { AFCE_JOB_STATUSES } from "./backendContracts";
import type {
  AccountRole,
  AfceResult,
  ApiError,
  AuditEvent,
  BystanderAssessment,
  CandidateRing,
  Evidence,
  NetworkLink,
  Operation,
  Report,
  RiskScore,
  SearchMetrics,
  Snapshot,
  Timeline,
  Transaction,
} from "./generated/contracts";
import type { BackendAfceJobStatus, BackendCase, BackendEventEnvelope } from "./backendContracts";

type Kind =
  | "version"
  | "id"
  | "ids"
  | "unit"
  | "count"
  | "minor"
  | "exposure"
  | "boolean"
  | "true"
  | "utc"
  | "currency"
  | "object"
  | "generation"
  | readonly string[];

export interface Spec {
  required: Record<string, Kind>;
  optional?: Record<string, Kind>;
}

export type Checked<T> = { ok: true; value: T } | { ok: false; missing: string[]; invalid: string[] };

const isId = (v: unknown): v is string => typeof v === "string" && v.length > 0;

function fits(kind: Kind, v: unknown): boolean {
  if (Array.isArray(kind)) return typeof v === "string" && kind.includes(v);
  switch (kind) {
    case "version":
      return v === "1.0.0";
    case "id":
      return isId(v);
    case "ids":
      return Array.isArray(v) && v.every(isId) && new Set(v).size === v.length;
    case "unit":
      return typeof v === "number" && v >= 0 && v <= 1;
    case "count":
      return Number.isSafeInteger(v) && (v as number) >= 0;
    case "minor":
      return Number.isSafeInteger(v) && (v as number) >= 1;
    case "exposure":
      return Number.isSafeInteger(v) && (v as number) >= 0;
    case "generation":
      return Number.isInteger(v) && (v as number) >= 1;
    case "boolean":
      return typeof v === "boolean";
    case "true":
      return v === true;
    case "utc":
      return typeof v === "string" && v.endsWith("Z") && !Number.isNaN(Date.parse(v));
    case "currency":
      return typeof v === "string" && /^[A-Z]{3}$/.test(v);
    case "object":
      return typeof v === "object" && v !== null && !Array.isArray(v);
  }
  return false;
}

export function check<T>(spec: Spec, raw: unknown): Checked<T> {
  if (typeof raw !== "object" || raw === null || Array.isArray(raw)) return { ok: false, missing: [], invalid: ["(not an object)"] };
  const r = raw as Record<string, unknown>;
  const out: Record<string, unknown> = {};
  const missing: string[] = [];
  const invalid: string[] = [];
  for (const [k, kind] of Object.entries(spec.required)) {
    if (!(k in r) || r[k] === null || r[k] === undefined) missing.push(k);
    else if (!fits(kind, r[k])) invalid.push(k);
    else out[k] = r[k];
  }
  for (const [k, kind] of Object.entries(spec.optional ?? {})) {
    if (!(k in r) || r[k] === null || r[k] === undefined) continue;
    if (!fits(kind, r[k])) invalid.push(k);
    else out[k] = r[k];
  }
  return missing.length || invalid.length ? { ok: false, missing, invalid } : { ok: true, value: out as T };
}

/** "missing graph_id, schema_version; invalid as_of" */
export function describeProblems(c: { missing: string[]; invalid: string[] }): string {
  return [c.missing.length && `missing ${c.missing.join(", ")}`, c.invalid.length && `invalid ${c.invalid.join(", ")}`].filter(Boolean).join("; ");
}

const V = { schema_version: "version" } as const;

export const specs = {
  snapshot: { required: { ...V, snapshot_id: "id", graph_id: "id", as_of: "utc" } } satisfies Spec,
  case: { required: { ...V, case_id: "id", ring_ids: "ids", evidence_ids: "ids", status: "id" }, optional: { run_id: "id" } } satisfies Spec,
  candidateRing: { required: { ...V, ring_id: "id", snapshot_id: "id", account_ids: "ids", score: "unit" } } satisfies Spec,
  riskScore: { required: { ...V, score_id: "id", account_id: "id", score: "unit", model_version: "id", as_of: "utc" } } satisfies Spec,
  accountRole: { required: { ...V, account_id: "id", ring_id: "id", snapshot_id: "id", role: ACCOUNT_ROLES, confidence: "unit" } } satisfies Spec,
  afceResult: { required: { ...V, run_id: "id", snapshot_id: "id", allocation_ids: "ids", evidence_ids: "ids", budget_exhausted: "boolean" } } satisfies Spec,
  searchMetrics: { required: { ...V, run_id: "id", explored: "count", pruned: "count", elapsed_ms: "count" } } satisfies Spec,
  bystander: {
    required: { ...V, account_id: "id", run_id: "id", evidence_ids: "ids", exposure_minor: "exposure", currency: "currency", review_required: "true" },
  } satisfies Spec,
  evidence: { required: { ...V, evidence_id: "id", run_id: "id", transaction_ids: "ids", observed_at: "utc" } } satisfies Spec,
  networkLink: { required: { ...V, source_ring_id: "id", target_ring_id: "id", kind: ["observed_transfer", "shared_identifier", "similarity"], evidence_ids: "ids" } } satisfies Spec,
  timeline: { required: { ...V, ring_id: "id", snapshot_ids: "ids" } } satisfies Spec,
  operation: {
    required: { ...V, operation_id: "id", ring_ids: "ids", evidence_ids: "ids" },
    optional: { dataset_id: "id", snapshot_id: "id", run_id: "id" },
  } satisfies Spec,
  /** The AFCE job status main's API answers (backendContracts.ts). `error` is checked as apiError. */
  afceJob: { required: { ...V, run_id: "id", status: AFCE_JOB_STATUSES }, optional: { error: "object" } } satisfies Spec,
  apiError: { required: { ...V, code: "id", message: "id", request_id: "id" } } satisfies Spec,
  transaction: {
    required: { ...V, transaction_id: "id", source_account_id: "id", destination_account_id: "id", amount_minor: "minor", currency: "currency", timestamp: "utc", dataset_id: "id" },
    optional: { channel: "id" },
  } satisfies Spec,
  auditEvent: { required: { ...V, event_id: "id", case_id: "id", actor_id: "id", action: "id", timestamp: "utc" } } satisfies Spec,
  report: { required: { ...V, case_id: "id", evidence_ids: "ids", summary: "id", generated_at: "utc" } } satisfies Spec,
  envelope: {
    required: {
      ...V,
      event_id: "id",
      event_type: ["transactions.ingested", "networks.candidate", "analysis.completed", "investigations.created"],
      generation: "generation",
      subject: "id",
      occurred_at: "utc",
      run_id: "id",
      payload: "object",
    },
  } satisfies Spec,
};

/** The contract type each spec checks, so callers get typed values back. */
export interface SpecTypes {
  snapshot: Snapshot;
  case: BackendCase;
  candidateRing: CandidateRing;
  riskScore: RiskScore;
  accountRole: AccountRole;
  afceResult: AfceResult;
  searchMetrics: SearchMetrics;
  bystander: BystanderAssessment;
  evidence: Evidence;
  networkLink: NetworkLink;
  timeline: Timeline;
  operation: Operation;
  afceJob: BackendAfceJobStatus;
  apiError: ApiError;
  transaction: Transaction;
  auditEvent: AuditEvent;
  report: Report;
  envelope: BackendEventEnvelope;
}

export const checkAs = <K extends keyof SpecTypes>(kind: K, raw: unknown) => check<SpecTypes[K]>(specs[kind], raw);
