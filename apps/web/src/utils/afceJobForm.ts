/**
 * Checks the Lab's AFCE job form against engine/afce-request before anything is
 * sent. The rules mirror contracts/schemas/v1/engine/afce-request.schema.json;
 * tests/unit/afceJob.test.tsx fails if they drift apart.
 *
 * Nothing here is made up: the ring and its snapshot come from ml/candidate-ring,
 * the seeds are transfers the workstation loaded, and the run ID is made in the
 * browser only because the API requires the caller to name the run.
 */
import type { BackendAfceRequest } from "@/api/backendContracts";
import type { CandidateRing, Transaction } from "@/api/generated/contracts";

export const AFCE_REQUEST_RULES = {
  run_id: { type: "string", minLength: 1 },
  snapshot_id: { type: "string", minLength: 1 },
  ring_id: { type: "string", minLength: 1 },
  seed_transaction_ids: { type: "array", minItems: 1, uniqueItems: true },
  max_states: { type: "integer", minimum: 1 },
} as const;

/** What the inputs hold, exactly as picked and typed. */
export interface AfceJobForm {
  /** ringKey() of the picked ring; "" when none is picked. */
  ring: string;
  seeds: string[];
  maxStates: string;
}

export type AfceJobFormErrors = Partial<Record<keyof AfceJobForm, string>>;

export type CheckedAfceJob = { ok: true; request: BackendAfceRequest } | { ok: false; errors: AfceJobFormErrors };

/** A ring ID is only unique within a snapshot. */
export const ringKey = (r: Pick<CandidateRing, "ring_id" | "snapshot_id">) => `${r.ring_id}@${r.snapshot_id}`;

/** Loaded transfers that touch one of the ring's accounts, oldest first. Only these are offered as seeds. */
export function seedCandidates(ring: Pick<CandidateRing, "account_ids">, transactions: Transaction[]): Transaction[] {
  const accounts = new Set(ring.account_ids);
  return transactions
    .filter((t) => accounts.has(t.source_account_id) || accounts.has(t.destination_account_id))
    .sort((a, b) => a.timestamp.localeCompare(b.timestamp) || a.transaction_id.localeCompare(b.transaction_id));
}

/** The caller names the run (contracts/api/README.md: conflicting reuse of an ID is rejected). */
export function newRunId(): string {
  const c = globalThis.crypto;
  const id =
    typeof c.randomUUID === "function"
      ? c.randomUUID()
      : Array.from(c.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");
  return `LAB-${id}`;
}

export function checkAfceJobForm(form: AfceJobForm, rings: CandidateRing[], transactions: Transaction[], runId: string): CheckedAfceJob {
  const errors: AfceJobFormErrors = {};
  const ring = rings.find((r) => ringKey(r) === form.ring);
  if (!ring) errors.ring = "Pick a ring.";

  const seeds = [...new Set(form.seeds)];
  const offered = ring ? new Map(seedCandidates(ring, transactions).map((t) => [t.transaction_id, t])) : new Map<string, Transaction>();
  const picked = seeds.flatMap((id) => (offered.has(id) ? [offered.get(id)!] : []));
  const datasets = [...new Set(picked.map((t) => t.dataset_id))];
  if (ring && seeds.length < AFCE_REQUEST_RULES.seed_transaction_ids.minItems) errors.seeds = "Pick at least one transfer.";
  else if (ring && picked.length !== seeds.length) errors.seeds = "Pick only this ring's loaded transfers.";
  else if (datasets.length > 1) errors.seeds = `The picked transfers name ${datasets.length} datasets (${datasets.join(", ")}). Pick transfers from one.`;

  const text = form.maxStates.trim();
  const n = Number(text);
  if (text === "") errors.maxStates = "Required.";
  else if (!/^-?\d+$/.test(text)) errors.maxStates = "Must be a whole number.";
  else if (!Number.isSafeInteger(n)) errors.maxStates = "Too large to send exactly.";
  else if (n < AFCE_REQUEST_RULES.max_states.minimum) errors.maxStates = `Must be ${AFCE_REQUEST_RULES.max_states.minimum} or more.`;

  if (!ring || Object.keys(errors).length > 0) return { ok: false, errors };
  return {
    ok: true,
    request: {
      schema_version: "1.0.0",
      run_id: runId,
      snapshot_id: ring.snapshot_id,
      ring_id: ring.ring_id,
      seed_transaction_ids: picked.map((t) => t.transaction_id),
      max_states: n,
      // Outside engine/afce-request, but the API accepts it and the worker needs it (H-019).
      ...(datasets[0] !== undefined && { dataset_id: datasets[0] }),
    },
  };
}
