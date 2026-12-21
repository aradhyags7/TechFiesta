/**
 * Works out which ring, snapshot and run belong to a case, using supplied
 * records only.
 *
 * investigation/case has no run_id (see apps/web/HANDOFFS.md), so the run is read
 * from the case's evidence. If the evidence names no run, or more than one, the
 * run stays null and the UI shows it as unavailable. The snapshot is the latest one
 * that has a record of the ring.
 */
import { useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { qk } from "../queryKeys";
import { LATEST, ringAsOf } from "@/utils/rings";
import { candidateRingsQuery, caseQuery, evidenceQuery, snapshotsQuery } from "./index";

export interface CaseContext {
  caseId: string;
  ringId: string | null;
  snapshotId: string | null;
  runId: string | null;
}

/** The single distinct value, or null when there is none or they disagree. */
export function onlyValue(values: string[]): string | null {
  const distinct = new Set(values);
  return distinct.size === 1 ? [...distinct][0]! : null;
}

/** Resolves to null when the case does not exist. */
export async function resolveCaseContext(client: QueryClient, caseId: string): Promise<CaseContext | null> {
  const c = await client.fetchQuery(caseQuery(caseId));
  if (!c) return null;
  const [rings, snapshots, evidence] = await Promise.all([
    client.fetchQuery(candidateRingsQuery()),
    client.fetchQuery(snapshotsQuery()),
    c.evidence_ids.length > 0 ? client.fetchQuery(evidenceQuery(c.evidence_ids)) : [],
  ]);
  const ringId = c.ring_ids[0] ?? null;
  return {
    caseId: c.case_id,
    ringId,
    snapshotId: (ringId && ringAsOf([ringId], rings, snapshots, LATEST)?.snapshot_id) || null,
    runId: onlyValue(evidence.map((e) => e.run_id)),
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
