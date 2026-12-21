/**
 * M3 · Network Explorer. The case's ring and its loaded neighbourhood, as known
 * at the replay cursor. Filters, highlights and layouts change what is drawn,
 * never the records behind it.
 */
import { useMemo, useState } from "react";
import { useAccountRoles, useCase, useEvidence, useFlowAllocations, useRiskScores } from "@/api/queries";
import { GraphFilters } from "@/components/controls/GraphFilters";
import { EmptyState, ErrorState, LoadingState, ProvenanceBadge } from "@/components/feedback/Provenance";
import { EvidenceList } from "@/components/panels/EvidenceList";
import { Legend } from "@/components/panels/Legend";
import { TransactionTable } from "@/components/tables/TransactionTable";
import { Button } from "@/components/ui/button";
import { Panel } from "@/components/ui/panel";
import { useCaseAtCursor } from "@/hooks/useCaseAtCursor";
import { useVisibleTransactions } from "@/hooks/useVisibleTransactions";
import { NO_FILTERS, useInvestigation } from "@/stores/investigation";
import { formatUtc } from "@/utils/time";
import { CaseGraph } from "@/visualization/graph/CaseGraph";
import { filterGraph, isFiltered } from "@/visualization/graph/filterGraph";
import { moneyPath, type Highlight } from "@/visualization/graph/moneyPath";
import { loadedNeighborhood } from "@/visualization/graph/neighborhood";
import { buildGraphVM, scoresAsOf } from "@/visualization/graph/viewModel";
import { timeLayout } from "@/visualization/layouts/timeLayout";
import { useStableLayout } from "@/visualization/layouts/useStableLayout";

const NONE: string[] = [];
/** The shared force layout is spaced for the large overview. A case graph needs room for labels. */
const FORCE_SPACING = 3;

export function NetworkExplorerView() {
  const { caseId, selection, mode, filters, expansion, setFilters, setExpanded } = useInvestigation();
  const { ringId, ring, isLoading, snapshotId, runId, runIsLater, asOf } = useCaseAtCursor();
  const { query, visible } = useVisibleTransactions();
  const [asTable, setAsTable] = useState(false);
  const [byTime, setByTime] = useState(false);
  const [followPath, setFollowPath] = useState(false);
  const [showFilters, setShowFilters] = useState(false);
  const [showEvidence, setShowEvidence] = useState(true);

  const ringAccounts = ring?.account_ids ?? NONE;
  const ringSet = useMemo(() => new Set(ringAccounts), [ringAccounts]);
  const around = useMemo(() => loadedNeighborhood(visible, ringAccounts, expansion), [visible, ringAccounts, expansion]);
  const scores = useRiskScores([...around.accounts]).data;
  const roles = useAccountRoles(ringId, snapshotId).data;
  const allocations = useFlowAllocations(runId).data;
  const all = useMemo(
    () =>
      buildGraphVM({
        transactions: visible,
        riskScores: scoresAsOf(scores, asOf),
        roles,
        allocations: runId ? allocations : undefined,
        accountFilter: around.accounts,
      }),
    [visible, scores, asOf, roles, allocations, runId, around],
  );
  const graph = useMemo(() => filterGraph(all, filters), [all, filters]);

  // Laid out before filtering, so a filter never moves what stays on screen.
  const settled = useStableLayout(all);
  const positions = useMemo(() => {
    if (byTime) return timeLayout(all);
    return new Map([...settled].map(([id, [x, y]]) => [id, [x * FORCE_SPACING, y * FORCE_SPACING] as const]));
  }, [byTime, all, settled]);

  const evidenceIds = useCase(caseId).data?.evidence_ids ?? NONE;
  const evidence = useEvidence(evidenceIds).data;
  const selectedEvidence = selection.kind === "evidence" ? evidence?.find((e) => e.evidence_id === selection.id) : undefined;
  const highlight = useMemo((): Highlight | null => {
    if (selectedEvidence) {
      const transactions = new Set(selectedEvidence.transaction_ids);
      const accounts = graph.edges.filter((e) => transactions.has(e.id)).flatMap((e) => [e.source, e.target]);
      return { transactions, accounts: new Set(accounts) };
    }
    return followPath ? moneyPath(graph.edges, selection) : null;
  }, [selectedEvidence, followPath, graph, selection]);
  const shownTransfers = useMemo(() => new Set(graph.edges.map((e) => e.id)), [graph]);
  const rows = useMemo(() => visible.filter((t) => shownTransfers.has(t.transaction_id)), [visible, shownTransfers]);

  if (!ringId) return <EmptyState title="No case open" hint="Open a case from the Command Center or Investigations." />;
  if (query.isError) return <ErrorState what="transactions" onRetry={() => void query.refetch()} />;
  if (query.isLoading || isLoading) return <LoadingState />;
  if (!ring) {
    return (
      <EmptyState
        title={`Ring ${ringId} has no record ${asOf ? `up to ${formatUtc(asOf)}` : "to show yet"}`}
        hint="It appears once the replay reaches a snapshot that contains it."
      />
    );
  }

  const account = selection.kind === "account" && around.accounts.has(selection.id) ? selection.id : null;
  const toggleExpand = (id: string) => setExpanded(id, !around.expanded.has(id));
  const filtered = isFiltered(filters);
  const notShown = visible.filter((t) => around.accounts.has(t.source_account_id) !== around.accounts.has(t.destination_account_id)).length;
  const selectionIsFiltered =
    (account !== null && !graph.nodes.some((n) => n.id === account)) ||
    (selection.kind === "transaction" && !shownTransfers.has(selection.id) && all.edges.some((e) => e.id === selection.id));

  return (
    <div className="h-full p-3">
      <Panel
        title={`Ring ${ringId} · snapshot ${snapshotId}`}
        className="h-full"
        actions={
          <>
            <ProvenanceBadge kind="incomplete">
              {`Incomplete: loaded data only${notShown > 0 ? ` · ${notShown} loaded transfers not shown` : ""}`}
            </ProvenanceBadge>
            <Button size="sm" variant="outline" onClick={() => setAsTable((v) => !v)}>{asTable ? "Graph" : "Table"}</Button>
          </>
        }
      >
        <div className="flex h-full flex-col">
          <div className="flex flex-wrap items-center gap-2 border-b border-border px-3 py-1.5 text-xs" role="group" aria-label="Graph tools">
            <div className="flex" role="group" aria-label="Layout">
              <Toggle on={!byTime} onClick={() => setByTime(false)}>Force</Toggle>
              <Toggle on={byTime} onClick={() => setByTime(true)}>Time order</Toggle>
            </div>
            <Toggle on={followPath} onClick={() => setFollowPath((v) => !v)}>Path focus</Toggle>
            <Toggle on={showFilters} onClick={() => setShowFilters((v) => !v)}>Filters</Toggle>
            <Toggle on={showEvidence} onClick={() => setShowEvidence((v) => !v)}>Evidence ({evidenceIds.length})</Toggle>
            {account && (
              <Button size="sm" variant="outline" onClick={() => toggleExpand(account)}>
                {around.expanded.has(account) ? "Collapse" : "Expand"} {account}
              </Button>
            )}
            {filtered && (
              <div className="ml-auto flex items-center gap-1.5">
                <ProvenanceBadge kind="incomplete">
                  {`Filtered view: ${graph.nodes.length} of ${all.nodes.length} accounts, ${graph.edges.length} of ${all.edges.length} transfers`}
                </ProvenanceBadge>
                <Button size="sm" variant="outline" onClick={() => setFilters(NO_FILTERS)}>Clear filters</Button>
              </div>
            )}
          </div>
          {showFilters && <GraphFilters graph={all} />}
          <Notes
            items={[
              around.withoutTransfers.length > 0 && `No loaded transfers yet for ${around.withoutTransfers.join(", ")}, so not drawn.`,
              runIsLater && "Attributed amounts are unavailable: the AFCE run analysed a snapshot after the replay time.",
              selectionIsFiltered && "The selected item is hidden by the filters.",
              followPath &&
                !selectedEvidence &&
                (highlight
                  ? "Path focus follows loaded transfers in time order. It is not AFCE attribution, and being on the path does not mean an account is involved."
                  : "Path focus: select an account or a transfer."),
            ]}
          />
          <div className="relative min-h-0 flex-1">
            {asTable ? (
              <TransactionTable rows={rows} highlightIds={highlight?.transactions} />
            ) : (
              <CaseGraph
                graph={graph}
                positions={positions}
                mode={mode}
                highlight={highlight}
                ringAccounts={ringSet}
                hidden={around.hidden}
                fitKey={`${ringId}/${byTime}`}
                onToggleExpand={toggleExpand}
                label={`Ring ${ringId}`}
              />
            )}
            {graph.nodes.length === 0 && (
              <div className="absolute inset-0 bg-surface">
                <EmptyState
                  title={filtered ? "Nothing matches the filters" : "No transfers loaded for this ring"}
                  hint={filtered ? "The records are unchanged. Clear the filters to see them." : undefined}
                />
              </div>
            )}
          </div>
          {showEvidence && (
            <section aria-label="Evidence drawer" className="max-h-40 shrink-0 overflow-auto border-t border-border px-3 py-2">
              <EvidenceList ids={evidenceIds} />
              {selectedEvidence && <EvidenceCoverage ids={selectedEvidence.transaction_ids} shown={shownTransfers} />}
            </section>
          )}
          {!asTable && (
            <>
              <Legend inline />
              <p className="px-3 pb-1.5 text-[11px] text-fg-muted">
                Dashed outline: not in the ring. +n: loaded transfers not shown. Double-click an account to expand or collapse it.
              </p>
            </>
          )}
        </div>
      </Panel>
    </div>
  );
}

function Toggle({ on, onClick, children }: { on: boolean; onClick: () => void; children: React.ReactNode }) {
  return <Button size="sm" variant={on ? "default" : "outline"} aria-pressed={on} onClick={onClick}>{children}</Button>;
}

function Notes({ items }: { items: (string | false)[] }) {
  const shown = items.filter((i) => i !== false);
  if (shown.length === 0) return null;
  return (
    <ul role="status" className="border-b border-border px-3 py-1 text-xs text-review">
      {shown.map((i) => <li key={i}>{i}</li>)}
    </ul>
  );
}

/** Says which of the evidence's transfers cannot be highlighted, so the graph never looks complete when it is not. */
function EvidenceCoverage({ ids, shown }: { ids: string[]; shown: ReadonlySet<string> }) {
  const missing = ids.filter((id) => !shown.has(id));
  return (
    <p role="status" className="mt-1.5 px-1.5 text-xs text-fg-muted">
      Highlighting {ids.length - missing.length} of {ids.length} transfers.
      {missing.length > 0 && <span className="text-review"> Not on the graph now: {missing.join(", ")}.</span>}
    </p>
  );
}
