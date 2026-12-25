/**
 * M2 · Command Center. Entry point of the demo: live graph + transaction stream
 * + case queue + status.
 */
import { lazy, Suspense, useCallback, useMemo, useState } from "react";
import { getSource } from "@/api/client";
import { useCandidateRings, useCases, useRiskScores, useSnapshots } from "@/api/queries";
import { useOpenCase } from "@/hooks/useOpenCase";
import { useReplayCursor, useVisibleTransactions } from "@/hooks/useVisibleTransactions";
import { usePlayback } from "@/stores/playback";
import { useInvestigation } from "@/stores/investigation";
import { NetworkOverview } from "@/visualization/graph/NetworkOverview";
import { can3d, MAX_3D_ACCOUNTS } from "@/visualization/graph/ring3d/limits";
import { Ring3DBoundary } from "@/visualization/graph/ring3d/Ring3DBoundary";
import { useStableLayout } from "@/visualization/layouts/useStableLayout";
import { buildGraphVM, scoresAsOf } from "@/visualization/graph/viewModel";
import { ringAsOf } from "@/utils/rings";
import { AccountTable } from "@/components/tables/AccountTable";
import { TransactionTable } from "@/components/tables/TransactionTable";
import { Legend } from "@/components/panels/Legend";
import { Panel } from "@/components/ui/panel";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState, LoadingState, Missing, ProvenanceBadge, StreamNotice } from "@/components/feedback/Provenance";

// Loaded the first time 3D is opened, never with the page.
const Ring3D = lazy(() => import("@/visualization/graph/ring3d/Ring3D"));

export function CommandCenterView() {
  const [txCursor, setTxCursor] = useState<string | undefined>(undefined);
  const { query, visible, asOf } = useVisibleTransactions(txCursor);
  const recent = usePlayback((s) => s.events);
  const mode = useInvestigation((s) => s.mode);
  const setMode = useInvestigation((s) => s.setMode);
  const [asList, setAsList] = useState(false);
  // 3D (the supplied candidate rings) is the default. 2D is the fallback: above MAX_3D_ACCOUNTS, or when the canvas fails.
  const [dim, setDim] = useState<"2d" | "3d">("3d");
  const [fallback, setFallback] = useState<string | null>(null);
  // Both ring-view buttons colour the 2D view by ring, so 2D and 3D show the same rings in the same colours.
  const showRings = useCallback(
    (d: "2d" | "3d") => {
      setDim(d);
      setMode("cluster");
    },
    [setMode],
  );
  const on3dFail = useCallback(() => {
    showRings("2d");
    setFallback("3D could not start here, so the 2D view is shown.");
  }, [showRings]);

  // Ask for every loaded account once, so the request does not change with each replayed event.
  const accountIds = useMemo(
    () => [...new Set((query.data ?? []).flatMap((t) => [t.source_account_id, t.destination_account_id]))],
    [query.data],
  );
  const visibleAccountSet = useMemo(
    () => new Set(visible.flatMap((t) => [t.source_account_id, t.destination_account_id])),
    [visible],
  );
  const allRings = useCandidateRings().data ?? [];
  const pageRings = useMemo(
    () => allRings.filter((r) => r.account_ids.some((id) => visibleAccountSet.has(id))),
    [allRings, visibleAccountSet],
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
    <ErrorState what="transactions" onRetry={() => void query.refetch()} error={query.error} />
  ) : null;
  const isEmpty = graph.nodes.length === 0;
  const allow3d = can3d(graph.nodes.length);
  const show3d = dim === "3d" && allow3d && !asList;

  return (
    <div className="flex h-full flex-col gap-3 p-3">
      <StreamNotice />
      <div className="grid min-h-0 flex-1 grid-cols-[1fr_360px] grid-rows-[minmax(0,1fr)_260px] gap-3">
        <Panel
          title="Live network"
          actions={
            <>
              {getSource().mode === "live" && (
                <div className="flex items-center gap-1">
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={!getSource().getNextTransactionsCursor?.() || query.isFetching}
                    title="Load the next 100 transactions from the live database"
                    onClick={() => {
                      const next = getSource().getNextTransactionsCursor?.();
                      if (next) setTxCursor(next);
                    }}
                  >
                    Next 100
                  </Button>
                  {txCursor && (
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={query.isFetching}
                      title="Return to the first 100 transactions"
                      onClick={() => setTxCursor(undefined)}
                    >
                      Reset
                    </Button>
                  )}
                </div>
              )}
              {getSource().mode === "fixture" && <ProvenanceBadge kind="synthetic" />}
              {/* A count only of what loaded: never 0 for transactions that could not be had. */}
              {query.isSuccess && <ProvenanceBadge kind="observed">{`${graph.nodes.length} accounts · ${graph.edges.length} tx (loaded)`}</ProvenanceBadge>}
              {query.isSuccess && allRings.length > 0 && (
                <ProvenanceBadge kind="observed">
                  {pageRings.length > 0
                    ? `${pageRings.length} / ${allRings.length} rings in window`
                    : "0 rings in window"}
                </ProvenanceBadge>
              )}
              <div className="flex" role="group" aria-label="Ring view">
                <Button size="sm" variant={dim === "2d" ? "default" : "outline"} className="rounded-r-none" aria-pressed={dim === "2d"} title="2D view of the supplied candidate rings" onClick={() => showRings("2d")}>2D</Button>
                <Button
                  size="sm"
                  variant={dim === "3d" ? "default" : "outline"}
                  className="rounded-l-none"
                  aria-pressed={dim === "3d"}
                  disabled={!allow3d}
                  title={allow3d ? "3D view of the supplied candidate rings" : `3D draws up to ${MAX_3D_ACCOUNTS.toLocaleString("en")} accounts; this view has ${graph.nodes.length.toLocaleString("en")}.`}
                  onClick={() => {
                    setFallback(null);
                    showRings("3d");
                  }}
                >
                  3D
                </Button>
              </div>
              <Button size="sm" variant="outline" onClick={() => setAsList((v) => !v)}>{asList ? "Graph" : "List"}</Button>
            </>
          }
        >
          {state ?? (
            <div className="flex h-full flex-col">
              <div className="relative min-h-0 flex-1">
                {asList ? (
                  <AccountTable nodes={graph.nodes} />
                ) : show3d ? (
                  <Ring3DBoundary onFail={on3dFail}>
                    <Suspense fallback={<LoadingState label="Loading 3D view…" />}>
                      <Ring3D graph={graph} onFail={on3dFail} />
                    </Suspense>
                  </Ring3DBoundary>
                ) : (
                  <NetworkOverview graph={graph} positions={positions} mode={mode} pulseEdgeIds={pulse} />
                )}
                {!asList && (fallback || (dim === "3d" && !allow3d)) && (
                  <div className="absolute bottom-2 left-2">
                    <ProvenanceBadge kind="incomplete">
                      {fallback ?? `3D draws up to ${MAX_3D_ACCOUNTS.toLocaleString("en")} accounts, so the 2D view is shown.`}
                    </ProvenanceBadge>
                  </div>
                )}
                {isEmpty && (
                  <div className="absolute inset-0">
                    <EmptyState title="No events yet" hint="Press Run live demo in the bottom bar to start the replay." />
                  </div>
                )}
              </div>
              {!asList && !show3d && <Legend inline />}
            </div>
          )}
        </Panel>

        <CaseQueue visibleAccountIds={visibleAccountSet} />

        <Panel title="Transaction stream" className="col-span-2">
          {state ?? <TransactionTable rows={rows} highlightIds={pulse} />}
        </Panel>
      </div>
    </div>
  );
}

function CaseQueue({ visibleAccountIds }: { visibleAccountIds: Set<string> }) {
  const cases = useCases();
  const rings = useCandidateRings().data ?? [];
  const snapshots = useSnapshots().data ?? [];
  const asOf = useReplayCursor();
  const status = usePlayback((s) => s.status);
  const openCase = useOpenCase();

  return (
    <Panel title="Suspicious case queue">
      {cases.isLoading && <LoadingState />}
      {cases.isError && <ErrorState what="cases" onRetry={() => void cases.refetch()} error={cases.error} />}
      {cases.data?.length === 0 && <EmptyState title="No cases in the queue" />}
      <ul className="divide-y divide-border">
        {(cases.data ?? []).map((c) => {
          const activeRing = ringAsOf(c.ring_ids, rings, snapshots, { status, asOf });
          const score = activeRing?.score;
          const inWindow = activeRing ? activeRing.account_ids.some((id) => visibleAccountIds.has(id)) : false;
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
              {activeRing && (
                <div className="text-xs text-fg-muted">
                  {inWindow ? "Ring present in current window" : "Ring not in current window"}
                </div>
              )}
              <Button
                size="sm"
                onClick={() => openCase(c.case_id, "/explorer")}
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
