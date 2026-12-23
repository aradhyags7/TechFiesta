/**
 * The open case as it was known at the replay cursor. During a replay the ring
 * record, and with it the snapshot, is the newest one reached, and so is the run:
 * the newest of the case's runs whose analysed snapshot the replay has reached.
 * Without a replay it is the snapshot and run that are open.
 */
import type { QueryClient } from "@tanstack/react-query";
import type { Baseline } from "@/api/mutations";
import { useCandidateRings, useSnapshots } from "@/api/queries";
import { newestRun, useCaseContext, type CaseContext, type CaseRun } from "@/api/queries/caseContext";
import { qk } from "@/api/queryKeys";
import { useReplayCursor } from "@/hooks/useVisibleTransactions";
import { useInvestigation } from "@/stores/investigation";
import { isReplaying, usePlayback } from "@/stores/playback";
import { LATEST, ringAsOf } from "@/utils/rings";

/** The open run, or during a replay the newest run reached. An unknown replay time (no events yet) reaches none. */
export function runAtCursor({ replaying, asOf, openRun, runs }: { replaying: boolean; asOf: string | null; openRun: string | null; runs: CaseRun[] }) {
  return !replaying ? openRun : asOf ? newestRun(runs, asOf) : null;
}

/**
 * The open case and the run its views compare against, read from the stores
 * rather than a render, so it is right even when the view that asked has gone.
 */
export function currentBaseline(qc: QueryClient): Baseline {
  const { caseId, runId: openRun } = useInvestigation.getState();
  const { status, asOf } = usePlayback.getState();
  const runs = caseId ? (qc.getQueryData<CaseContext | null>(qk.caseContext(caseId))?.runs ?? []) : [];
  return { caseId, runId: runAtCursor({ replaying: isReplaying({ status, asOf }), asOf, openRun, runs }) };
}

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
  const context = useCaseContext(caseId).data;
  const runs = context?.runs ?? [];

  const replaying = isReplaying({ status, asOf });
  const own = rings.data ?? [];
  const ring = !ringId
    ? undefined
    : !replaying && openSnapshot
      ? own.find((r) => r.ring_id === ringId && r.snapshot_id === openSnapshot)
      : ringAsOf([ringId], own, snapshots, replaying ? { status, asOf } : LATEST);

  const runId = runAtCursor({ replaying, asOf, openRun, runs });
  return {
    ringId,
    ring,
    isLoading: rings.isLoading || snapshotQuery.isLoading,
    /** Null when the ring has no record yet. Without a ring, the snapshot picked in the bottom bar. */
    snapshotId: ringId ? (ring?.snapshot_id ?? null) : openSnapshot,
    runId,
    /** The case has a run, but the replay has not reached a snapshot one analysed. */
    runIsLater: replaying && !runId && (runs.length > 0 ? !asOf || runs.every((r) => Date.parse(r.asOf) > Date.parse(asOf)) : !!openRun),
    /** Snapshot times could not be had (e.g. live snapshots outside the contract), so "not reached" is unknown. */
    snapshotsFailed: snapshotQuery.isError,
    /** Why the run is unknown (live mode), if it is: show it, never "no run". */
    runsUnavailable: context?.runsUnavailable ?? null,
    caseId,
    replaying,
    asOf,
  };
}
