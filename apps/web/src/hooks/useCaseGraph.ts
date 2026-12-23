/**
 * The case graph every view draws: the ring and its loaded neighbourhood, with
 * the supplied scores, roles and attributed amounts of the given snapshot and
 * run. Network Explorer passes the transfers up to the replay cursor; Chronos
 * passes those of the snapshot it shows.
 *
 * Laid out before filtering, so a filter never moves what stays on screen.
 */
import { useMemo } from "react";
import type { Transaction } from "@/api/generated/contracts";
import { useAccountRoles, useFlowAllocations, useRiskScores } from "@/api/queries";
import { useInvestigation } from "@/stores/investigation";
import { filterGraph } from "@/visualization/graph/filterGraph";
import { loadedNeighborhood } from "@/visualization/graph/neighborhood";
import { buildGraphVM, scoresAsOf } from "@/visualization/graph/viewModel";
import { useStableLayout, type Positions } from "@/visualization/layouts/useStableLayout";

/** The shared force layout is spaced for the large overview. A case graph needs room for labels. */
const FORCE_SPACING = 3;
const NONE: string[] = [];

export interface CaseGraphInput {
  transactions: Transaction[];
  ringId: string | null;
  /** Members of the ring record shown. */
  ringAccounts: string[] | undefined;
  snapshotId: string | null;
  runId: string | null;
  /** Scores later than this are not shown. null: the latest. */
  asOf: string | null;
}

export function useCaseGraph({ transactions, ringId, ringAccounts = NONE, snapshotId, runId, asOf }: CaseGraphInput) {
  const filters = useInvestigation((s) => s.filters);
  const expansion = useInvestigation((s) => s.expansion);
  const ringSet = useMemo(() => new Set(ringAccounts), [ringAccounts]);
  const around = useMemo(() => loadedNeighborhood(transactions, ringAccounts, expansion), [transactions, ringAccounts, expansion]);
  const scores = useRiskScores([...around.accounts]).data;
  const roles = useAccountRoles(ringId, snapshotId);
  const allocations = useFlowAllocations(runId).data;
  const all = useMemo(
    () =>
      buildGraphVM({
        transactions,
        riskScores: scoresAsOf(scores, asOf),
        roles: roles.data,
        allocations: runId ? allocations : undefined,
        accountFilter: around.accounts,
      }),
    [transactions, scores, asOf, roles.data, allocations, runId, around],
  );
  const graph = useMemo(() => filterGraph(all, filters), [all, filters]);
  const settled = useStableLayout(all);
  const forcePositions: Positions = useMemo(
    () => new Map([...settled].map(([id, [x, y]]) => [id, [x * FORCE_SPACING, y * FORCE_SPACING] as const])),
    [settled],
  );
  return { all, graph, around, ringSet, roles, forcePositions };
}
