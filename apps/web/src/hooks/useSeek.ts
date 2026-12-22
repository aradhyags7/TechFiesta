/**
 * The one way to move the replay to a snapshot, shared by the bottom bar and
 * Chronos. contracts/interfaces/backend-to-frontend.md: "On replay seek,
 * discard obsolete events and replace the snapshot before resuming." In order:
 *
 * 1. pause;
 * 2. start a new generation, which empties the event buffer and the rate chart;
 * 3. load the snapshot: its transfers, the ring records and the open ring's roles;
 * 4. reset what was derived from the old time. A selected account or transfer
 *    that the snapshot does not contain goes back to the case, and so does an
 *    allocation or evidence, because each belongs to a run and a seek can change
 *    the run;
 * 5. resume, but only if it was playing.
 *
 * A load that finishes after a newer seek or a reset changes nothing.
 */
import { useCallback, useMemo } from "react";
import { useQueryClient, type QueryClient } from "@tanstack/react-query";
import type { Snapshot, Transaction } from "@/api/generated/contracts";
import { candidateRingsQuery, rolesQuery, transactionsQuery, useSnapshots } from "@/api/queries";
import { useInvestigation, type Selection } from "@/stores/investigation";
import { usePlayback } from "@/stores/playback";

export interface LoadedSnapshot {
  transactions: Transaction[];
}

/** A snapshot never changes once taken, so data already cached for it is reused. */
export async function loadSnapshot(qc: QueryClient, snapshot: Snapshot, ringId: string | null): Promise<LoadedSnapshot> {
  const [transactions] = await Promise.all([
    qc.ensureQueryData(transactionsQuery(snapshot.as_of)),
    qc.ensureQueryData(candidateRingsQuery()),
    ringId ? qc.ensureQueryData(rolesQuery(ringId, snapshot.snapshot_id)) : null,
  ]);
  return { transactions };
}

/** What stays selected after a seek. Without the snapshot's transfers, nothing time-bound stays. */
export function selectionAfterSeek(selection: Selection, transactions: Transaction[] | null, caseId: string | null): Selection {
  const fallback: Selection = caseId ? { kind: "case", id: caseId } : { kind: "none" };
  switch (selection.kind) {
    case "none":
    case "case":
    case "ring":
    case "role":
      return selection;
    case "account":
      return transactions?.some((t) => t.source_account_id === selection.id || t.destination_account_id === selection.id) ? selection : fallback;
    case "transaction":
      return transactions?.some((t) => t.transaction_id === selection.id) ? selection : fallback;
    case "allocation":
    case "evidence":
      return fallback;
  }
}

/** Returns true when this seek's snapshot loaded and nothing newer replaced it. */
export async function seekToSnapshot(snapshot: Snapshot, load: (s: Snapshot) => Promise<LoadedSnapshot>): Promise<boolean> {
  const before = usePlayback.getState();
  const resume = before.status === "playing" || before.status === "buffering";
  before.pause();
  const generation = before.seek(snapshot.as_of);
  useInvestigation.getState().setSnapshot(snapshot.snapshot_id);
  if (resume) usePlayback.getState().setStatus("buffering");

  let loaded: LoadedSnapshot | null = null;
  try {
    loaded = await load(snapshot);
  } catch {
    // The views report the failed queries themselves, with a retry.
  }
  if (usePlayback.getState().generation !== generation) return false;

  const investigation = useInvestigation.getState();
  const next = selectionAfterSeek(investigation.selection, loaded?.transactions ?? null, investigation.caseId);
  if (next !== investigation.selection) investigation.select(next, { open: false });
  investigation.hover({ kind: "none" });

  // Pressing Pause while it loaded leaves it paused.
  const now = usePlayback.getState();
  if (resume && now.status === "buffering") {
    if (loaded) now.play();
    else now.pause();
  }
  return loaded !== null;
}

/** The snapshot a step lands on: the nearest one after or before the cursor. Without a cursor, the first or the last. */
export function stepTarget(sorted: Snapshot[], asOf: string | null, direction: 1 | -1): Snapshot | undefined {
  if (!asOf) return direction > 0 ? sorted[0] : sorted.at(-1);
  const at = Date.parse(asOf);
  return direction > 0 ? sorted.find((s) => Date.parse(s.as_of) > at) : sorted.findLast((s) => Date.parse(s.as_of) < at);
}

export function useSeek() {
  const qc = useQueryClient();
  const query = useSnapshots();
  const snapshots = useMemo(
    () => [...(query.data ?? [])].sort((a, b) => Date.parse(a.as_of) - Date.parse(b.as_of)),
    [query.data],
  );
  const seek = useCallback(
    (snapshot: Snapshot) => seekToSnapshot(snapshot, (s) => loadSnapshot(qc, s, useInvestigation.getState().ringId)),
    [qc],
  );
  return { snapshots, seek };
}
