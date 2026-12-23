/**
 * The homepage's view of the synthetic demo fixture. Everything here is read from
 * src/mocks/fixtures/syntheticDemo.ts: nothing is copied, and no score, role or
 * ring is worked out here. The page shows supplied values as of one snapshot.
 */
import {
  accountRoles,
  afceResults,
  candidateRings,
  cases,
  flowAllocations,
  riskScores,
  snapshots,
  transactions,
} from "@/mocks/fixtures/syntheticDemo";

/** Scores, roles and rings as of this snapshot (11:00). */
export const SNAPSHOT_ID = "S3";
const asOf = snapshots.find((s) => s.snapshot_id === SNAPSHOT_ID)!.as_of;

export interface HomeTransfer {
  id: string;
  from: string;
  to: string;
  /** Observed amount in rupees. */
  rupees: number;
  /** HH:MM, as recorded. */
  time: string;
  /** In the money-tracing run for this snapshot. */
  traced: boolean;
  /** Traced, and its receiver is in a candidate ring at this snapshot: drawn in copper. */
  tracedIntoRing: boolean;
}

export type Kind = "ivory" | "copper" | "bronze" | "sage";

export interface HomeAccount {
  id: string;
  /** Supplied score at the snapshot, or null when none is supplied. */
  score: number | null;
  /** Supplied role at the snapshot, as recorded (e.g. "pass_through"), or null. */
  role: string | null;
  /** Candidate ring this account is in at the snapshot, if any. */
  ringId: string | null;
  /** The case that holds that ring, if any. */
  caseId: string | null;
  kind: Kind;
}

const rupees = (minor: number) => minor / 100;

const latestScore = (id: string): number | null => {
  const s = riskScores.filter((r) => r.account_id === id && r.as_of <= asOf).sort((a, b) => a.as_of.localeCompare(b.as_of));
  return s.at(-1)?.score ?? null;
};

export const rings = candidateRings.filter((r) => r.snapshot_id === SNAPSHOT_ID);
const ringOf = (id: string) => rings.find((r) => r.account_ids.includes(id)) ?? null;
const caseOf = (ringId: string | null) => (ringId ? cases.find((c) => c.ring_ids.includes(ringId))?.case_id ?? null : null);

/** The money-tracing run on this snapshot. */
export const tracingRunId = afceResults.find((r) => r.snapshot_id === SNAPSHOT_ID)?.run_id ?? null;
const tracedIds = new Set(flowAllocations.filter((a) => a.run_id === tracingRunId).map((a) => a.transaction_id));

export const transfers: HomeTransfer[] = transactions.map((t) => {
  const traced = tracedIds.has(t.transaction_id);
  return {
    id: t.transaction_id,
    from: t.source_account_id,
    to: t.destination_account_id,
    rupees: rupees(t.amount_minor),
    time: t.timestamp.slice(11, 16),
    traced,
    tracedIntoRing: traced && ringOf(t.destination_account_id) !== null,
  };
});

/** Display class only: it follows the supplied role and score, and decides nothing. */
const kindOf = (score: number | null, role: string | null): Kind =>
  role === "bystander" ? "sage" : score === null ? "ivory" : score >= 0.75 ? "copper" : "bronze";

const ids = [...new Set(transactions.flatMap((t) => [t.source_account_id, t.destination_account_id]))];

export const accounts: HomeAccount[] = ids.map((id) => {
  const score = latestScore(id);
  const role = accountRoles.find((r) => r.account_id === id && r.snapshot_id === SNAPSHOT_ID)?.role ?? null;
  const ringId = ringOf(id)?.ring_id ?? null;
  return { id, score, role, ringId, caseId: caseOf(ringId), kind: kindOf(score, role) };
});

export const accountById = Object.fromEntries(accounts.map((a) => [a.id, a])) as Record<string, HomeAccount>;

export const transfersOf = (id: string) => transfers.filter((t) => t.from === id || t.to === id);

/** Sum of observed amounts, for display. Not an attributed or traced amount. */
export const observed = (id: string, dir: "in" | "out") =>
  transfers.filter((t) => (dir === "in" ? t.to === id : t.from === id)).reduce((s, t) => s + t.rupees, 0);

/** Traced transfers into this account whose receiver is not in a candidate ring. */
export const tracedOutsideRing = (id: string) => transfers.filter((t) => t.to === id && t.traced && !t.tracedIntoRing);

export const inr = (n: number) => "₹" + n.toLocaleString("en-IN");

const ROLE_LABEL: Record<string, string> = {
  distributor: "Distributor",
  pass_through: "Pass-through",
  consolidator: "Consolidator",
  exit: "Exit",
  unknown: "Unknown",
  bystander: "Potential bystander, review required",
};
export const roleLabel = (a: HomeAccount) => (a.role ? ROLE_LABEL[a.role] ?? a.role : "No role supplied");
export const scoreLabel = (a: HomeAccount) => (a.score === null ? "Unavailable" : a.score.toFixed(2));
/** "candidate ring SYN-C1 (suspected)", for use inside a sentence. */
export const ringLabel = (ringId: string) => `candidate ring ${ringId} (suspected)`;
