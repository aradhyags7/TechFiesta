/**
 * M2 · Command Center. Entry point of the demo: live graph + transaction stream
 * + case queue + status.
 */
import { useMemo, useState } from "react";
import { useNavigate } from "react-router";
import { caseSearch, type OpenCaseState } from "@/app/deepLink";
import { getSource } from "@/api/client";
import { useCandidateRings, useCases, useRiskScores, useSnapshots } from "@/api/queries";
import { useReplayCursor, useVisibleTransactions } from "@/hooks/useVisibleTransactions";
import { usePlayback } from "@/stores/playback";
import { useInvestigation } from "@/stores/investigation";
import { NetworkOverview } from "@/visualization/graph/NetworkOverview";
import { useStableLayout } from "@/visualization/layouts/useStableLayout";
import { buildGraphVM, scoresAsOf } from "@/visualization/graph/viewModel";
import { ringAsOf } from "@/utils/rings";
import { AccountTable } from "@/components/tables/AccountTable";
import { TransactionTable } from "@/components/tables/TransactionTable";
import { Legend } from "@/components/panels/Legend";
import { Panel } from "@/components/ui/panel";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState, LoadingState, Missing, ProvenanceBadge, StreamNotice } from "@/components/feedback/Provenance";

export function CommandCenterView() {
  const { query, visible, asOf } = useVisibleTransactions();
  const recent = usePlayback((s) => s.events);
  const mode = useInvestigation((s) => s.mode);
  const [asList, setAsList] = useState(false);

  // Ask for every loaded account once, so the request does not change with each replayed event.
  const accountIds = useMemo(
    () => [...new Set((query.data ?? []).flatMap((t) => [t.source_account_id, t.destination_account_id]))],
    [query.data],
  );
  const scores = useRiskScores(accountIds).data;
  const risk = useMemo(() => scoresAsOf(scores, asOf), [scores, asOf]);
  const graph = useMemo(() => buildGraphVM({ transactions: visible, riskScores: risk }), [visible, risk]);
  // Kept here, not in the renderer, so positions survive the list view and an empty replay start.
  const positions = useStableLayout(graph);
  const rows = useMemo(() => [...visible].reverse(), [visible]);
  // Recomputed with the graph, not per event, so the highlight always matches a drawn edge.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const pulse = useMemo(() => new Set(recent.slice(-3).map((e) => e.payload.transaction_id)), [visible]);

  const state = query.isLoading ? (
    <LoadingState />
  ) : query.isError ? (
    <ErrorState what="transactions" onRetry={() => void query.refetch()} />
  ) : null;
  const isEmpty = graph.nodes.length === 0;

  return (
    <div className="flex h-full flex-col gap-3 p-3">
      <StreamNotice />
      <div className="grid min-h-0 flex-1 grid-cols-[1fr_360px] grid-rows-[minmax(0,1fr)_260px] gap-3">
        <Panel
          title="Live network"
          actions={
            <>
              {getSource().mode === "fixture" && <ProvenanceBadge kind="synthetic" />}
              <ProvenanceBadge kind="observed">{`${graph.nodes.length} accounts · ${graph.edges.length} tx (loaded)`}</ProvenanceBadge>
              <Button size="sm" variant="outline" onClick={() => setAsList((v) => !v)}>{asList ? "Graph" : "List"}</Button>
            </>
          }
        >
          {state ?? (
            <div className="flex h-full flex-col">
              <div className="relative min-h-0 flex-1">
                {asList ? <AccountTable nodes={graph.nodes} /> : <NetworkOverview graph={graph} positions={positions} mode={mode} pulseEdgeIds={pulse} />}
                {isEmpty && (
                  <div className="absolute inset-0">
                    <EmptyState title="No events yet" hint="Press play in the bottom bar to start the replay." />
                  </div>
                )}
              </div>
              {!asList && <Legend inline />}
            </div>
          )}
        </Panel>

        <CaseQueue />

        <Panel title="Transaction stream" className="col-span-2">
          {query.isLoading ? <LoadingState /> : <TransactionTable rows={rows} highlightIds={pulse} />}
        </Panel>
      </div>
    </div>
  );
}

function CaseQueue() {
  const cases = useCases();
  const rings = useCandidateRings().data ?? [];
  const snapshots = useSnapshots().data ?? [];
  const asOf = useReplayCursor();
  const status = usePlayback((s) => s.status);
  const openCaseId = useInvestigation((s) => s.caseId);
  const select = useInvestigation((s) => s.select);
  const navigate = useNavigate();

  return (
    <Panel title="Suspicious case queue">
      {cases.isLoading && <LoadingState />}
      {cases.isError && <ErrorState what="cases" onRetry={() => void cases.refetch()} />}
      {cases.data?.length === 0 && <EmptyState title="No cases in the queue" />}
      <ul className="divide-y divide-border">
        {(cases.data ?? []).map((c) => {
          const score = ringAsOf(c.ring_ids, rings, snapshots, { status, asOf })?.score;
          return (
            <li key={c.case_id} className="space-y-1 p-3 text-sm">
              <div className="flex items-center justify-between">
                <span className="font-mono">{c.case_id}</span>
                <span className="text-xs uppercase text-fg-muted">{c.status}</span>
              </div>
              <div className="flex justify-between text-xs text-fg-muted">
                <span>ring {c.ring_ids.join(", ")}</span>
                <span>supplied score: {score?.toFixed(2) ?? <Missing />}</span>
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
