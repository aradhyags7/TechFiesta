/**
 * The open case as it was known at the replay cursor. During a replay the ring
 * record, and with it the snapshot, is the newest one reached, and so is the run:
 * the newest of the case's runs whose analysed snapshot the replay has reached.
 * Without a replay it is the snapshot and run that are open.
 */
import { useCandidateRings, useSnapshots } from "@/api/queries";
import { newestRun, useCaseContext } from "@/api/queries/caseContext";
import { useReplayCursor } from "@/hooks/useVisibleTransactions";
import { useInvestigation } from "@/stores/investigation";
import { isReplaying, usePlayback } from "@/stores/playback";
import { LATEST, ringAsOf } from "@/utils/rings";

export function useCaseAtCursor() {
  const caseId = useInvestigation((s) => s.caseId);
  const ringId = useInvestigation((s) => s.ringId);
  const openSnapshot = useInvestigation((s) => s.snapshotId);
  const openRun = useInvestigation((s) => s.runId);
  const status = usePlayback((s) => s.status);
  const asOf = useReplayCursor();
  const rings = useCandidateRings();
  const snapshotQuery = useSnapshots();
  const snapshots = snapshotQuery.data ?? [];
  const runs = useCaseContext(caseId).data?.runs ?? [];

  const replaying = isReplaying({ status, asOf });
  const own = rings.data ?? [];
  const ring = !ringId
    ? undefined
    : !replaying && openSnapshot
      ? own.find((r) => r.ring_id === ringId && r.snapshot_id === openSnapshot)
      : ringAsOf([ringId], own, snapshots, replaying ? { status, asOf } : LATEST);

  // An unknown replay time (no events yet) reaches no snapshot.
  const runId = !replaying ? openRun : asOf ? newestRun(runs, asOf) : null;
  return {
    ringId,
    ring,
    isLoading: rings.isLoading || snapshotQuery.isLoading,
    /** Null when the ring has no record yet. Without a ring, the snapshot picked in the bottom bar. */
    snapshotId: ringId ? (ring?.snapshot_id ?? null) : openSnapshot,
    runId,
    /** The case has a run, but the replay has not reached a snapshot one analysed. */
    runIsLater: replaying && !runId && (runs.length > 0 ? !asOf || runs.every((r) => Date.parse(r.asOf) > Date.parse(asOf)) : !!openRun),
    replaying,
    asOf,
  };
}
