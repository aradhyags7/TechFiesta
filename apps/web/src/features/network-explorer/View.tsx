/**
 * M3 · Network Explorer. Focused case graph. Starter uses PreviewGraph; the
 * agreed renderer is AntV G6 (visualization/graph/G6CaseGraph.tsx — to build).
 */
import { useMemo, useState } from "react";
import { useAccountRoles, useCandidateRings, useFlowAllocations, useRiskScores, useTransactions } from "@/api/queries";
import { useInvestigation } from "@/stores/investigation";
import { useReplayCursor } from "@/hooks/useVisibleTransactions";
import { buildGraphVM, scoresAsOf } from "@/visualization/graph/viewModel";
import { PreviewGraph } from "@/visualization/graph/PreviewGraph";
import { TransactionTable } from "@/components/tables/TransactionTable";
import { Legend } from "@/components/panels/Legend";
import { Panel } from "@/components/ui/panel";
import { Button } from "@/components/ui/button";
import { EmptyState, ProvenanceBadge } from "@/components/feedback/Provenance";

export function NetworkExplorerView() {
  const { ringId, snapshotId, runId, mode } = useInvestigation();
  const [asTable, setAsTable] = useState(false);
  const ring = useCandidateRings().data?.find((r) => r.ring_id === ringId);
  const tx = useTransactions().data ?? [];
  const accounts = useMemo(() => new Set(ring?.account_ids ?? []), [ring]);
  // Include one-hop counterparties so the bystander (M) and source (A) are visible.
  const neighborhood = useMemo(() => {
    const s = new Set(accounts);
    for (const t of tx) {
      if (accounts.has(t.source_account_id)) s.add(t.destination_account_id);
      if (accounts.has(t.destination_account_id)) s.add(t.source_account_id);
    }
    return s;
  }, [accounts, tx]);
  const scores = useRiskScores([...neighborhood]).data;
  const asOf = useReplayCursor();
  const risk = useMemo(() => scoresAsOf(scores, asOf), [scores, asOf]);
  const roles = useAccountRoles(ringId, snapshotId).data;
  const allocs = useFlowAllocations(runId).data;
  const graph = useMemo(
    () => buildGraphVM({ transactions: tx, riskScores: risk, roles, allocations: allocs, accountFilter: neighborhood }),
    [tx, risk, roles, allocs, neighborhood],
  );

  if (!ringId) return <EmptyState title="No case open" hint="Open a case from the Command Center queue." />;

  return (
    <div className="flex h-full flex-col gap-3 p-3">
      <Panel
        title={`Ring ${ringId} · snapshot ${snapshotId ?? "latest"}`}
        className="relative flex-1"
        actions={
          <>
            <ProvenanceBadge kind="incomplete">1-hop neighborhood</ProvenanceBadge>
            <Button size="sm" variant="outline" onClick={() => setAsTable((v) => !v)}>{asTable ? "Graph" : "Table"}</Button>
          </>
        }
      >
        {asTable ? (
          <TransactionTable rows={tx.filter((t) => graph.edges.some((e) => e.id === t.transaction_id))} />
        ) : (
          <PreviewGraph graph={graph} mode={mode} label={`Ring ${ringId}`} />
        )}
        {!asTable && <div className="absolute bottom-3 left-3"><Legend /></div>}
      </Panel>
    </div>
  );
}
