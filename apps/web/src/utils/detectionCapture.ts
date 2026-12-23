/**
 * Lab evaluation mode: what the detection views had produced by a replay time,
 * frozen so that withheld ground truth can be shown next to it afterwards.
 * Lists of supplied IDs only, nothing scored or grouped.
 */
import type { CandidateRing, Evidence, Snapshot } from "@/api/generated/contracts";

export interface DetectionCapture {
  /** The replay time captured at. null: no replay, so everything loaded. */
  asOf: string | null;
  /** The newest snapshot reached by then, or null if none was. */
  snapshotId: string | null;
  /** Candidate rings on that snapshot. */
  ringIds: string[];
  /** Transfers named by evidence of runs whose snapshot had been reached. */
  transactionIds: string[];
}

export function detectionOutput(input: {
  asOf: string | null;
  snapshots: Snapshot[];
  rings: CandidateRing[];
  evidence: Evidence[];
  /** Snapshot each run analysed, from its AFCE result. */
  runSnapshot: ReadonlyMap<string, string>;
}): DetectionCapture {
  const limit = input.asOf === null ? Infinity : Date.parse(input.asOf);
  const reached = input.snapshots.filter((s) => Date.parse(s.as_of) <= limit).sort((a, b) => Date.parse(a.as_of) - Date.parse(b.as_of));
  const last = reached.at(-1) ?? null;
  const reachedIds = new Set(reached.map((s) => s.snapshot_id));
  const unique = (ids: string[]) => [...new Set(ids)].sort();
  return {
    asOf: input.asOf,
    snapshotId: last?.snapshot_id ?? null,
    ringIds: last ? unique(input.rings.filter((r) => r.snapshot_id === last.snapshot_id).map((r) => r.ring_id)) : [],
    transactionIds: unique(
      input.evidence.filter((e) => reachedIds.has(input.runSnapshot.get(e.run_id) ?? "")).flatMap((e) => e.transaction_ids),
    ),
  };
}
