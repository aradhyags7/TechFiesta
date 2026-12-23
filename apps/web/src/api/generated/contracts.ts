/**
 * TypeScript mirror of contracts/schemas/v1 (draft exchange format 1.0.0).
 *
 * Hand-written from the JSON Schemas in the repository. Do NOT add fields here
 * that the schemas do not define: request a contract change instead
 * (contracts/COMPATIBILITY.md). When a codegen step is agreed, replace this file
 * with generated output and keep the same exported names.
 *
 * Conventions from the contracts:
 * - Timestamps are UTC ISO-8601 strings ending in "Z".
 * - Money is integer minor units (`amount_minor`) + ISO-4217 `currency`.
 * - IDs are opaque strings scoped to the dataset.
 * - score / confidence are normalized values, NOT calibrated probabilities.
 */

export type SchemaVersion = "1.0.0";
export type IsoUtc = string;
export type Currency = string; // ^[A-Z]{3}$

interface Versioned {
  schema_version: SchemaVersion;
}

// ---------- common ----------
export interface ApiError extends Versioned {
  code: string;
  message: string;
  request_id: string;
}
export interface Money extends Versioned {
  amount_minor: number;
  currency: Currency;
}
export interface Pagination extends Versioned {
  limit: number;
  cursor?: string;
}

// ---------- domain ----------
export interface Account extends Versioned {
  account_id: string;
  dataset_id: string;
}
export interface Counterparty extends Versioned {
  counterparty_id: string;
  dataset_id: string;
  account_id?: string;
}
export interface Graph extends Versioned {
  graph_id: string;
  account_ids: string[];
  transaction_ids: string[];
  as_of: IsoUtc;
}
export interface Snapshot extends Versioned {
  snapshot_id: string;
  graph_id: string;
  as_of: IsoUtc;
}
export interface Transaction extends Versioned {
  transaction_id: string;
  source_account_id: string;
  destination_account_id: string;
  amount_minor: number; // >= 1
  currency: Currency;
  timestamp: IsoUtc;
  channel?: string;
  dataset_id: string;
}

// ---------- ml ----------
export interface RiskScore extends Versioned {
  score_id: string;
  account_id: string;
  score: number; // 0..1
  model_version: string;
  as_of: IsoUtc;
}
export interface CandidateRing extends Versioned {
  ring_id: string;
  snapshot_id: string;
  account_ids: string[];
  score: number; // 0..1
  dataset_id?: string;
  run_id?: string;
  currency?: Currency;
}
export type RiskScoreStatus =
  | (RiskScore & {
      dataset_id: string;
      snapshot_id: string;
      run_id: string;
      currency: Currency;
      status: "present";
    })
  | {
      dataset_id: string;
      account_id: string;
      as_of: IsoUtc;
      status: "missing";
      score: null;
    };
export interface Embedding extends Versioned {
  account_id: string;
  model_version: string;
  vector: number[];
}

// ---------- engine ----------
export interface AfceRequest extends Versioned {
  run_id: string;
  snapshot_id: string;
  ring_id: string;
  seed_transaction_ids: string[];
  max_states: number;
}
export interface AfceResult extends Versioned {
  run_id: string;
  snapshot_id: string;
  allocation_ids: string[];
  evidence_ids: string[];
  budget_exhausted: boolean;
}
export interface FlowAllocation extends Versioned {
  allocation_id: string;
  run_id: string;
  transaction_id: string;
  amount_minor: number; // attributed amount, >= 0
  currency: Currency;
}
export interface SearchMetrics extends Versioned {
  run_id: string;
  explored: number;
  pruned: number;
  elapsed_ms: number;
}
export interface CounterfactualRequest extends Versioned {
  scenario_id: string;
  run_id: string;
  excluded_account_ids: string[];
}
export interface CounterfactualResult extends Versioned {
  scenario_id: string;
  baseline_run_id: string;
  simulated_run_id: string;
  affected_account_ids: string[];
}

// ---------- intelligence ----------
export const ACCOUNT_ROLES = [
  "collector",
  "distributor",
  "pass_through",
  "consolidator",
  "exit",
  "coordinator",
  "bystander",
  "unknown",
] as const;
export type AccountRoleKind = (typeof ACCOUNT_ROLES)[number];

export interface AccountRole extends Versioned {
  account_id: string;
  ring_id: string;
  snapshot_id: string;
  role: AccountRoleKind;
  confidence: number; // 0..1, not a calibrated probability
}
export interface BystanderAssessment extends Versioned {
  account_id: string;
  run_id: string;
  evidence_ids: string[];
  exposure_minor: number;
  currency: Currency;
  review_required: true;
}
export interface Emergence extends Versioned {
  ring_id: string;
  estimated_at: IsoUtc;
  detected_at: IsoUtc;
}
export interface Fingerprint extends Versioned {
  ring_id: string;
  snapshot_id: string;
  descriptor_version: string;
  vector: number[];
}
export type NetworkLinkKind = "observed_transfer" | "shared_identifier" | "similarity";
export interface NetworkLink extends Versioned {
  source_ring_id: string;
  target_ring_id: string;
  kind: NetworkLinkKind;
  evidence_ids: string[];
  link_id?: string;
  dataset_id?: string;
  snapshot_id?: string;
  run_id?: string;
}
export interface Operation extends Versioned {
  operation_id: string;
  ring_ids: string[];
  evidence_ids: string[];
  dataset_id?: string;
  snapshot_id?: string;
  run_id?: string;
}
export interface Timeline extends Versioned {
  ring_id: string;
  snapshot_ids: string[];
}

// ---------- investigation ----------
export interface AuditEvent extends Versioned {
  event_id: string;
  case_id: string;
  actor_id: string;
  action: string;
  timestamp: IsoUtc;
}
export interface Case extends Versioned {
  case_id: string;
  ring_ids: string[];
  evidence_ids: string[];
  status: string;
}
export type EvidenceSource = "afce_evidence" | "identifier_associations";
export interface Evidence extends Versioned {
  evidence_id: string;
  run_id: string;
  transaction_ids: string[];
  observed_at: IsoUtc;
  dataset_id?: string;
  snapshot_id?: string;
  currency?: Currency;
  evidence_source?: EvidenceSource;
}
export interface Explanation extends Versioned {
  case_id: string;
  evidence_ids: string[];
  text: string;
}
export interface Feedback extends Versioned {
  case_id: string;
  decision: string;
  reviewed_at: IsoUtc;
  reviewer_id: string;
}
export interface Report extends Versioned {
  case_id: string;
  evidence_ids: string[];
  summary: string;
  generated_at: IsoUtc;
}

// ---------- simulation ----------
export interface SimulationConfiguration extends Versioned {
  scenario_id: string;
  seed: number;
  event_count: number;
}
export interface Scenario extends Versioned {
  scenario_id: string;
  dataset_id: string;
  synthetic: true;
}
export interface SimulationResult extends Versioned {
  scenario_id: string;
  dataset_id: string;
  event_count: number;
  synthetic: true;
}
/** Withheld planted truth. Only ever shown in the Lab's evaluation mode. */
export interface GroundTruth extends Versioned {
  scenario_id: string;
  ring_ids: string[];
  transaction_ids: string[];
}

// ---------- events (contracts/events/README.md) ----------
export type EventSubject =
  | "transactions.ingested"
  | "networks.candidate"
  | "analysis.completed"
  | "investigations.created";

/**
 * Event envelope described in contracts/events/README.md. No JSON Schema yet:
 * treat as provisional until Shrikar publishes it.
 */
export interface EventEnvelope<P = unknown> {
  event_id: string;
  schema_version: SchemaVersion;
  subject: EventSubject;
  occurred_at: IsoUtc;
  run_id: string;
  payload: P;
}
