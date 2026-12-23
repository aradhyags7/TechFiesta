/**
 * M4 · AFCE fund-flow reconstruction. One run at a time: the newest of the case's
 * runs, or during a replay the newest one whose snapshot has been reached.
 * Observed and attributed amounts stay side by side and are never mixed, and
 * allocations are never added up, because some may be alternative hypotheses.
 */
import { SnapshotsRetry } from "@/components/feedback/SnapshotsRetry";
import { useMemo, useState } from "react";
import { useAfceResult, useEvidence, useFlowAllocations, useSearchMetrics, useSnapshots } from "@/api/queries";
import { EmptyState, ErrorState, LoadingState, ProvenanceBadge } from "@/components/feedback/Provenance";
import { EvidenceList } from "@/components/panels/EvidenceList";
import { RunStatus } from "@/components/panels/RunStatus";
import { AllocationTable } from "@/components/tables/AllocationTable";
import { Panel } from "@/components/ui/panel";
import { useCaseAtCursor } from "@/hooks/useCaseAtCursor";
import { useVisibleTransactions } from "@/hooks/useVisibleTransactions";
import { useInvestigation } from "@/stores/investigation";
import { useTokens } from "@/stores/theme";
import { formatUtc } from "@/utils/time";
import { FlowDiagram } from "@/visualization/flow/FlowDiagram";
import { flowInput, joinRun } from "@/visualization/flow/joinRun";
import { accountColors, accountPositions, positionLabel } from "@/visualization/flow/positions";
import { timeExpand, type FlowBand, type TimeExpandedFlow } from "@/visualization/flow/timeExpanded";
import { useFlowLayout } from "@/visualization/layouts/useFlowLayout";

/** Above this many transfers the diagram would be unreadable and slow to lay out, so only the table is shown. */
export const MAX_DRAWN_TRANSFERS = 400;
const NONE: string[] = [];

/** A few IDs and how many more, so a long list cannot push the diagram off screen. */
export function someIds(ids: string[], shown = 5): string {
  return ids.length <= shown + 1 ? ids.join(", ") : `${ids.slice(0, shown).join(", ")} and ${ids.length - shown} more`;
}

export function AfceView() {
  const caseId = useInvestigation((s) => s.caseId);
  const selection = useInvestigation((s) => s.selection);
  const select = useInvestigation((s) => s.select);
  const { runId, runIsLater, asOf, runsUnavailable } = useCaseAtCursor();
  const result = useAfceResult(runId);
  const allocations = useFlowAllocations(runId);
  const metrics = useSearchMetrics(runId);
  const snapshots = useSnapshots().data;
  const { query, visible } = useVisibleTransactions();
  const evidence = useEvidence(result.data?.evidence_ids ?? NONE).data;
  const [currencyChoice, setCurrency] = useState<string | null>(null);

  const run = result.data;
  const joined = useMemo(() => (run && allocations.data ? joinRun(run, allocations.data, visible) : null), [run, allocations.data, visible]);
  const currency = joined && (currencyChoice && joined.currencies.includes(currencyChoice) ? currencyChoice : joined.currencies[0]);
  const input = useMemo(() => (joined && currency ? flowInput(joined, currency) : null), [joined, currency]);
  // Replay events change `visible` all the time. Lay out again only when the run's own records change.
  const flowKey = input ? `${currency}|${input.transactions.map((t) => t.transaction_id).join()}|${input.allocations.map((a) => a.allocation_id).join()}` : null;
  const tooMany = (input?.transactions.length ?? 0) > MAX_DRAWN_TRANSFERS;
  // eslint-disable-next-line react-hooks/exhaustive-deps -- flowKey stands for the content of `input`
  const flow = useMemo(() => (input && !tooMany ? timeExpand(input.transactions, input.allocations) : null), [flowKey, tooMany]);
  const layout = useFlowLayout(flow);

  const selectedRow = selection.kind === "allocation" ? joined?.rows.find((r) => r.allocationId === selection.id) : undefined;
  const selectedBand = selectedRow?.allocation?.transaction_id ?? (selection.kind === "transaction" ? selection.id : null);
  const selectedAccount = selection.kind === "account" ? selection.id : null;
  const highlight = useMemo((): ReadonlySet<string> | null => {
    if (selection.kind === "evidence") return new Set(evidence?.find((e) => e.evidence_id === selection.id)?.transaction_ids ?? []);
    if (selectedBand) return new Set([selectedBand]);
    if (selectedAccount && flow) return new Set(flow.bands.filter((b) => b.from === selectedAccount || b.to === selectedAccount).map((b) => b.id));
    return null;
  }, [selection, evidence, selectedBand, selectedAccount, flow]);

  if (!caseId) return <EmptyState title="No case open" hint="Open a case from the Command Center or Investigations." />;
  if (runIsLater) {
    return (
      <EmptyState
        title={`No AFCE run up to ${formatUtc(asOf)}`}
        hint="This case's runs analysed later snapshots. The view fills in when the replay reaches one."
      />
    );
  }
  if (!runId && runsUnavailable) return <EmptyState title="Unavailable: AFCE run" hint={runsUnavailable} action={<SnapshotsRetry />} />;
  if (!runId) {
    return (
      <EmptyState
        title="No AFCE run for this case"
        hint="Runs are found through the case's evidence until a case can name its run (awaiting Shrikar, H-001)."
      />
    );
  }
  if (result.isError || allocations.isError) {
    return <ErrorState what={`AFCE run ${runId}`} onRetry={() => void Promise.all([result.refetch(), allocations.refetch()])} error={result.error ?? allocations.error} />;
  }
  if (result.isLoading || allocations.isLoading || query.isLoading) return <LoadingState label="Loading the AFCE run…" />;
  if (!run || !joined) return <EmptyState title={`AFCE run ${runId} was not found`} />;

  const onSelectBand = (b: FlowBand) =>
    select(b.allocations.length === 1 ? { kind: "allocation", id: b.allocations[0]!.allocation_id } : { kind: "transaction", id: b.id });
  const several = flow?.bands.filter((b) => b.allocations.length > 1).length ?? 0;
  const otherCurrencies = joined.rows.filter((r) => r.transaction && r.transaction.currency !== currency).length;
  const snapshotAsOf = snapshots?.find((s) => s.snapshot_id === run.snapshot_id)?.as_of ?? null;

  return (
    <div className="flex h-full flex-col gap-3 p-3">
      <RunStatus result={run} metrics={metrics.data} metricsLoading={metrics.isLoading} snapshotAsOf={snapshotAsOf} />
      <Panel
        title={`Fund flow · run ${run.run_id}`}
        className="min-h-0 flex-[3]"
        actions={
          <>
            {run.budget_exhausted && <ProvenanceBadge kind="incomplete">Partial</ProvenanceBadge>}
            <ProvenanceBadge kind="observed">Observed: band width</ProvenanceBadge>
            <ProvenanceBadge kind="attributed">Attributed: bright strip</ProvenanceBadge>
            {joined.currencies.length > 1 && (
              <select
                aria-label="Currency"
                className="rounded border border-control bg-surface-2 px-1.5 py-0.5 text-xs"
                value={currency ?? ""}
                onChange={(e) => setCurrency(e.target.value)}
              >
                {joined.currencies.map((c) => <option key={c}>{c}</option>)}
              </select>
            )}
          </>
        }
      >
        <div className="flex h-full flex-col">
          <Notes
            items={[
              run.budget_exhausted && "Partial run: the search budget ran out (budget_exhausted), so allocations may be missing.",
              several > 0 &&
                `${several} ${several === 1 ? "transfer has" : "transfers have"} more than one allocation. They may be alternative hypotheses, so each is listed on its own and none is added up.`,
              joined.missingAllocations.length > 0 && `The run lists allocations with no record: ${someIds(joined.missingAllocations)}.`,
              joined.missingTransfers.length > 0 && `Allocations name transfers that are not loaded: ${someIds(joined.missingTransfers)}.`,
              otherCurrencies > 0 && `Showing ${currency} only. ${otherCurrencies} allocations are on transfers in other currencies.`,
              !!flow?.sameSecond.length && `Transfers in the same second (${someIds(flow.sameSecond)}) are drawn in ID order. That order does not show which came first.`,
            ]}
          />
          <div className="flex min-h-0 flex-1">
          <FlowRail flow={flow} several={several} />
          <div className="relative m-2 min-h-0 flex-1 overflow-hidden rounded-lg bg-canvas">
            {!input || input.transactions.length === 0 ? (
              <EmptyState title="No transfers to draw" hint="None of the run's allocations names a loaded transfer." />
            ) : tooMany ? (
              <EmptyState
                title={`${input.transactions.length} transfers are too many to draw`}
                hint={`The diagram shows up to ${MAX_DRAWN_TRANSFERS}. Every allocation is in the table below.`}
              />
            ) : layout.error ? (
              <EmptyState title="The flow could not be laid out" hint="Every allocation is in the table below." />
            ) : layout.pending || !layout.geometry ? (
              <LoadingState label="Laying out the flow…" />
            ) : (
              <FlowDiagram
                flow={flow!}
                geometry={layout.geometry}
                highlight={highlight}
                selectedBand={selectedBand}
                selectedAccount={selectedAccount}
                partial={run.budget_exhausted}
                fitKey={`${run.run_id}/${currency}`}
                onSelectBand={onSelectBand}
                onSelectBox={(box) => select({ kind: "account", id: box.account })}
                label={`Run ${run.run_id}`}
              />
            )}
          </div>
          </div>
          <FlowNotes />
        </div>
      </Panel>
      <div className="grid min-h-0 flex-[2] grid-cols-[minmax(0,1fr)_260px] gap-3">
        <Panel title={`Allocations (${joined.rows.length} listed by the run)`} className="min-h-0">
          <AllocationTable rows={joined.rows} highlightIds={highlight} />
        </Panel>
        <Panel title="Evidence of this run" className="min-h-0">
          <div className="h-full overflow-auto p-2">
            <EvidenceList ids={run.evidence_ids} />
          </div>
        </Panel>
      </div>
    </div>
  );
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

/** The summary and key beside the diagram: counts only, never a sum of amounts. */
function FlowRail({ flow, several }: { flow: TimeExpandedFlow | null; several: number }) {
  const { color, categoricalPalette } = useTokens();
  const colors = useMemo(() => (flow ? accountColors(flow, categoricalPalette, color.unknown) : new Map<string, string>()), [flow, categoricalPalette, color.unknown]);
  const positions = useMemo(() => (flow ? accountPositions(flow) : null), [flow]);
  const accounts = colors.size;
  return (
    <aside aria-label="Flow summary and key" className="flex w-48 shrink-0 flex-col gap-3 overflow-y-auto border-r border-border p-3 text-xs">
      {flow && (
        <div className="grid grid-cols-2 gap-3">
          <Stat value={flow.bands.length} label={flow.bands.length === 1 ? "transfer drawn" : "transfers drawn"} />
          <Stat value={accounts} label={accounts === 1 ? "account" : "accounts"} />
          {several > 0 && <Stat value={several} label="with alternative allocations, not combined" className="col-span-2 text-review" />}
        </div>
      )}
      {positions && (
        <div>
          <h3 className="mb-1 font-bold text-fg-muted">Accounts</h3>
          <ul className="space-y-0.5">
            {[...colors].map(([account, fill]) => (
              <li key={account} className="flex items-center gap-2">
                <span className="inline-block h-3.5 w-2 shrink-0 rounded-sm" style={{ background: fill }} aria-hidden="true" />
                <span className="font-mono font-bold">{account}</span>
                <span className="truncate text-fg-muted">{positionLabel(positions.get(account)!).toLowerCase()}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </aside>
  );
}

function Stat({ value, label, className }: { value: number; label: string; className?: string }) {
  return (
    <p className={className}>
      <span className="block font-serif text-3xl leading-none font-bold tabular-nums">{value}</span>
      <span className="mt-1 block text-fg-muted">{label}</span>
    </p>
  );
}

function FlowNotes() {
  const { color, categoricalPalette } = useTokens();
  const [a, b, c] = categoricalPalette;
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-0.5 border-t border-border px-3 py-1.5 text-[11px] text-fg-muted">
      <span className="flex items-center gap-1.5">
        <svg width="28" height="10" aria-hidden="true">
          <defs>
            <linearGradient id="afce-key-band"><stop offset="0%" stopColor={a} /><stop offset="50%" stopColor={b} /><stop offset="100%" stopColor={c} /></linearGradient>
          </defs>
          <rect y="1" width="28" height="8" rx="2" fill="url(#afce-key-band)" fillOpacity={0.35} />
        </svg>
        Observed amount (width)
      </span>
      <span className="flex items-center gap-1.5">
        <svg width="28" height="10" aria-hidden="true"><rect y="1" width="28" height="8" rx="2" fill="url(#afce-key-band)" fillOpacity={0.35} /><rect y="1" width="28" height="5" fill="url(#afce-key-band)" /><line x1="0" y1="6.5" x2="28" y2="6.5" stroke={color.accent} strokeWidth="1.5" /></svg>
        Attributed (bright, same scale)
      </span>
      <span className="flex items-center gap-1.5">
        <svg width="28" height="10" aria-hidden="true"><line x1="0" y1="5" x2="28" y2="5" stroke={color.fgMuted} strokeDasharray="4 4" /></svg>
        Same account, later
      </span>
      <span><b className="font-mono text-fg">%</b> share of what a bar received</span>
      <span>
        A bar is an account between sends. An account that receives again after sending gets a new bar, so a loop shows it twice. Bar
        height is layout only.
      </span>
      <span>No step-by-step search replay: the engine publishes no trace events yet (awaiting Aradhya and Shrikar, H-007).</span>
    </div>
  );
}
