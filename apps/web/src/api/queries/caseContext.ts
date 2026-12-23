/**
 * Works out which ring, snapshot and run belong to a case, using supplied
 * records only.
 *
 * investigation/case has no run_id (see H-001 in apps/web/HANDOFFS.md), so the
 * runs are read from the case's evidence. The open run is the one on the newest
 * snapshot; a replay shows the newest one it has reached (useCaseAtCursor). If two
 * runs share that snapshot, it is unclear which applies, so the run stays null
 * and the UI shows it as unavailable. The snapshot is the latest one that has a
 * record of the ring.
 *
 * Live mode: snapshots, rings, evidence or a run result the API cannot give in
 * contract form (Unavailable) leave what depends on them unknown, so the case
 * still opens, with its snapshot and run shown as Unavailable. Other errors still
 * fail the case.
 */
import { useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { qk } from "../queryKeys";
import { LATEST, ringAsOf } from "@/utils/rings";
import type { Snapshot } from "@/api/generated/contracts";
import { afceQuery, candidateRingsQuery, caseQuery, evidenceQuery, snapshotsQuery } from "./index";
import { isUnavailable } from "../http";

/** Unavailable resolves to `fallback` and is noted; any other error is thrown on. */
const unknownIfUnavailable =
  <T,>(fallback: T, notes: string[]) =>
  (e: unknown): T => {
    if (!isUnavailable(e)) throw e;
    notes.push(e.message);
    return fallback;
  };

export interface CaseContext {
  caseId: string;
  ringId: string | null;
  snapshotId: string | null;
  runId: string | null;
  /** Every run the evidence names whose result and snapshot time are known, oldest first. */
  runs: CaseRun[];
  /**
   * Live mode: why the runs could not be worked out (snapshots, evidence or a run
   * result Unavailable). Views show this instead of claiming there is no run.
   */
  runsUnavailable?: string;
}

export interface CaseRun {
  runId: string;
  snapshotId: string;
  /** When the analysed snapshot was taken. */
  asOf: string;
}

/** The run on the newest snapshot at or before `asOf` (null: no limit). Null if none, or if two share it. */
export function newestRun(runs: CaseRun[], asOf: string | null): string | null {
  const limit = asOf === null ? Infinity : Date.parse(asOf);
  const reached = runs.filter((r) => Date.parse(r.asOf) <= limit);
  const last = reached.at(-1);
  if (!last) return null;
  return reached.filter((r) => Date.parse(r.asOf) === Date.parse(last.asOf)).length === 1 ? last.runId : null;
}

/** Runs whose result names a snapshot of known time, oldest first. */
export function caseRuns(results: ({ run_id: string; snapshot_id: string } | null)[], snapshots: Snapshot[]): CaseRun[] {
  const times = new Map(snapshots.map((s) => [s.snapshot_id, s.as_of]));
  return results
    .flatMap((r) => {
      const asOf = r && times.get(r.snapshot_id);
      return r && asOf ? [{ runId: r.run_id, snapshotId: r.snapshot_id, asOf }] : [];
    })
    .sort((a, b) => Date.parse(a.asOf) - Date.parse(b.asOf) || a.runId.localeCompare(b.runId));
}

/** Resolves to null when the case does not exist. */
export async function resolveCaseContext(client: QueryClient, caseId: string): Promise<CaseContext | null> {
  const c = await client.fetchQuery(caseQuery(caseId));
  if (!c) return null;
  const notes: string[] = [];
  const [rings, snapshots, evidence] = await Promise.all([
    client.fetchQuery(candidateRingsQuery()).catch(unknownIfUnavailable([], [])),
    client.fetchQuery(snapshotsQuery()).catch(unknownIfUnavailable([], notes)),
    c.evidence_ids.length > 0 ? client.fetchQuery(evidenceQuery(c.evidence_ids)).catch(unknownIfUnavailable([], notes)) : [],
  ]);
  const ringId = c.ring_ids[0] ?? null;
  const explicitRunId = (c as { run_id?: string }).run_id ?? null;
  const evidenceRunIds = [...new Set(evidence.map((e) => e.run_id))];
  const runIds = evidenceRunIds.length > 0 ? evidenceRunIds : explicitRunId ? [explicitRunId] : [];
  const results = await Promise.all(runIds.map((id) => client.fetchQuery(afceQuery(id)).catch(unknownIfUnavailable(null, notes))));
  const runs = caseRuns(results, snapshots);
  return {
    caseId: c.case_id,
    ringId,
    snapshotId: (ringId && ringAsOf([ringId], rings, snapshots, LATEST)?.snapshot_id) || null,
    runId: newestRun(runs, null) ?? explicitRunId,
    runs,
    ...(notes.length > 0 && { runsUnavailable: `the case's runs cannot be placed in time. ${notes.join(" ")}` }),
  };
}

export function useCaseContext(caseId: string | null) {
  const client = useQueryClient();
  return useQuery({
    queryKey: qk.caseContext(caseId ?? ""),
    queryFn: () => resolveCaseContext(client, caseId!),
    enabled: !!caseId,
    retry: false, // the inner fetches already retry
  });
}
