/**
 * M2 · Command Center. Entry point of the demo: live graph + transaction stream
 * + case queue + status. Starter version uses the SVG PreviewGraph; upgrade the
 * overview to cosmos.gl (and a PixiJS movement layer) per the plan.
 */
import { useMemo } from "react";
import { useNavigate } from "react-router";
import { caseSearch, type OpenCaseState } from "@/app/deepLink";
import { useCandidateRings, useCases, useRiskScores, useTransactions } from "@/api/queries";
import { usePlayback } from "@/stores/playback";
import { useInvestigation } from "@/stores/investigation";
import { buildGraphVM } from "@/visualization/graph/viewModel";
import { PreviewGraph } from "@/visualization/graph/PreviewGraph";
import { TransactionTable } from "@/components/tables/TransactionTable";
import { Legend } from "@/components/panels/Legend";
import { Panel } from "@/components/ui/panel";
import { Button } from "@/components/ui/button";
import { EmptyState, LoadingState, ProvenanceBadge } from "@/components/feedback/Provenance";

export function CommandCenterView() {
  const txQ = useTransactions();
  const asOf = usePlayback((s) => s.asOf);
  const status = usePlayback((s) => s.status);
  const recent = usePlayback((s) => s.events);
  const mode = useInvestigation((s) => s.mode);

  // Display-only cut of the canonical list at the playback cursor. In live mode,
  // replace with the authoritative snapshot fetched on seek.
  const visible = useMemo(() => {
    const all = txQ.data ?? [];
    if (status === "idle" && !asOf) return all;
    return asOf ? all.filter((t) => t.timestamp <= asOf) : [];
  }, [txQ.data, asOf, status]);

  const accountIds = useMemo(() => [...new Set(visible.flatMap((t) => [t.source_account_id, t.destination_account_id]))], [visible]);
  const risk = useRiskScores(accountIds).data;
  const graph = useMemo(() => buildGraphVM({ transactions: visible, riskScores: risk }), [visible, risk]);
  const pulse = useMemo(() => new Set(recent.slice(-3).map((e) => e.payload.transaction_id)), [recent]);

  return (
    <div className="grid h-full grid-cols-[1fr_360px] grid-rows-[1fr_260px] gap-3 p-3">
      <Panel
        title="Live network"
        className="relative"
        actions={<ProvenanceBadge kind="observed">{`${graph.nodes.length} accounts · ${graph.edges.length} tx (loaded)`}</ProvenanceBadge>}
      >
        {txQ.isLoading ? (
          <LoadingState />
        ) : graph.nodes.length === 0 ? (
          <EmptyState title="No events yet" hint="Press play in the bottom bar to start the replay." />
        ) : (
          <PreviewGraph graph={graph} mode={mode} pulseEdgeIds={pulse} />
        )}
        <div className="absolute bottom-3 left-3"><Legend /></div>
      </Panel>

      <CaseQueue />

      <Panel title="Transaction stream" className="col-span-2">
        <TransactionTable rows={[...visible].reverse()} highlightIds={pulse} />
      </Panel>
    </div>
  );
}

function CaseQueue() {
  const cases = useCases();
  const rings = useCandidateRings().data ?? [];
  const openCaseId = useInvestigation((s) => s.caseId);
  const select = useInvestigation((s) => s.select);
  const navigate = useNavigate();

  return (
    <Panel title="Suspicious case queue">
      {cases.isLoading && <LoadingState />}
      <ul className="divide-y divide-border">
        {(cases.data ?? []).map((c) => {
          const ring = rings.find((r) => c.ring_ids.includes(r.ring_id));
          return (
            <li key={c.case_id} className="space-y-1 p-3 text-sm">
              <div className="flex items-center justify-between">
                <span className="font-mono">{c.case_id}</span>
                <span className="text-xs uppercase text-fg-muted">{c.status}</span>
              </div>
              <div className="flex justify-between text-xs text-fg-muted">
                <span>ring {c.ring_ids.join(", ")}</span>
                <span>supplied score: {ring ? ring.score.toFixed(2) : "Unavailable"}</span>
              </div>
              <Button
                size="sm"
                onClick={() => {
                  // The deep link opens the case (useCaseDeepLink). If it is already open, just select it.
                  if (openCaseId === c.case_id) select({ kind: "case", id: c.case_id });
                  const state: OpenCaseState = { openInspector: true };
                  navigate({ pathname: "/explorer", search: caseSearch(c.case_id) }, { state });
                }}
              >
                Open in Network Explorer
              </Button>
            </li>
          );
        })}
      </ul>
    </Panel>
  );
}
