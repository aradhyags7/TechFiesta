/**
 * The open case as it was known at the replay cursor. During a replay the ring
 * record, and with it the snapshot, is the newest one reached, and a run counts
 * only once the replay has reached the snapshot it analysed. Without a replay it
 * is the snapshot and run that are open.
 */
import { useAfceResult, useCandidateRings, useSnapshots } from "@/api/queries";
import { useReplayCursor } from "@/hooks/useVisibleTransactions";
import { useInvestigation } from "@/stores/investigation";
import { isReplaying, usePlayback } from "@/stores/playback";
import { LATEST, ringAsOf } from "@/utils/rings";

export function useCaseAtCursor() {
  const ringId = useInvestigation((s) => s.ringId);
  const openSnapshot = useInvestigation((s) => s.snapshotId);
  const openRun = useInvestigation((s) => s.runId);
  const status = usePlayback((s) => s.status);
  const asOf = useReplayCursor();
  const rings = useCandidateRings();
  const snapshotQuery = useSnapshots();
  const snapshots = snapshotQuery.data ?? [];
  const run = useAfceResult(openRun).data;

  const replaying = isReplaying({ status, asOf });
  const own = rings.data ?? [];
  const ring = !ringId
    ? undefined
    : !replaying && openSnapshot
      ? own.find((r) => r.ring_id === ringId && r.snapshot_id === openSnapshot)
      : ringAsOf([ringId], own, snapshots, replaying ? { status, asOf } : LATEST);

  const runTime = snapshots.find((s) => s.snapshot_id === run?.snapshot_id)?.as_of;
  const runReached = !replaying || (!!runTime && !!asOf && runTime <= asOf);
  return {
    ringId,
    ring,
    isLoading: rings.isLoading || snapshotQuery.isLoading,
    /** Null when the ring has no record yet. Without a ring, the snapshot picked in the bottom bar. */
    snapshotId: ringId ? (ring?.snapshot_id ?? null) : openSnapshot,
    runId: runReached ? openRun : null,
    /** A run is open, but it analysed a snapshot the replay has not reached. */
    runIsLater: !!openRun && !runReached,
    replaying,
    asOf,
  };
}
