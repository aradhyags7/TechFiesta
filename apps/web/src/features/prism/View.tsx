/**
 * M6 · Prism, counterfactual investigation. The baseline is the case's AFCE run
 * at the replay cursor and is never changed. A scenario names accounts to
 * exclude from that run; the hypothetical next to it is drawn only from the
 * result the source supplies, and only against the run it was submitted with.
 *
 * The UI never works out a result or a difference. engine/counterfactual-result
 * carries run IDs and affected accounts only, so deltas are "not supplied".
 */
import { SnapshotsRetry } from "@/components/feedback/SnapshotsRetry";
import { useEffect, useMemo, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import type { CounterfactualRequest, CounterfactualResult } from "@/api/generated/contracts";
import { nextScenarioId, useCounterfactuals, useSubmitCounterfactual, type CounterfactualScenario } from "@/api/mutations";
import { useAfceResult, useFlowAllocations } from "@/api/queries";
import { EmptyState, ErrorState, LoadingState, Missing, ProvenanceBadge } from "@/components/feedback/Provenance";
import { Button } from "@/components/ui/button";
import { Panel } from "@/components/ui/panel";
import { currentBaseline, useCaseAtCursor } from "@/hooks/useCaseAtCursor";
import { useCaseGraph } from "@/hooks/useCaseGraph";
import { useVisibleTransactions } from "@/hooks/useVisibleTransactions";
import { isSelected, useInvestigation } from "@/stores/investigation";
import { useTokens } from "@/stores/theme";
import { cn } from "@/utils/cn";
import { formatMinor } from "@/utils/money";
import { formatUtc } from "@/utils/time";
import { CaseGraph } from "@/visualization/graph/CaseGraph";
import type { AccountMark } from "@/visualization/graph/G6CaseGraph";
import { withRun, type GraphVM } from "@/visualization/graph/viewModel";
import type { Positions } from "@/visualization/layouts/useStableLayout";

export const HYPOTHETICAL = "Hypothetical · simulated · synthetic";
export const NO_DELTAS = "Deltas: not supplied. The counterfactual result carries run IDs and affected accounts only (awaiting Aradhya, H-012).";

export function PrismView() {
  const qc = useQueryClient();
  const caseId = useInvestigation((s) => s.caseId);
  const scenarioId = useInvestigation((s) => s.scenarioId);
  const setScenario = useInvestigation((s) => s.setScenario);
  const setExpanded = useInvestigation((s) => s.setExpanded);
  const { ringId, ring, isLoading, snapshotId, runId, runIsLater, asOf, runsUnavailable } = useCaseAtCursor();
  const { query, visible } = useVisibleTransactions();
  const base = useCaseGraph({ transactions: visible, ringId, ringAccounts: ring?.account_ids, snapshotId, runId, asOf });
  // The same cache entry useCaseGraph reads. Until it loads, no transfer may look unattributed.
  const baseAllocations = useFlowAllocations(runId);
  const scenarios = useCounterfactuals(caseId);
  const submit = useSubmitCounterfactual(caseId, () => currentBaseline(qc));
  const [asTable, setAsTable] = useState(false);

  if (!caseId || !ringId) return <EmptyState title="No case open" hint="Open a case from the Command Center or Investigations." />;
  if (query.isError) return <ErrorState what="transactions" onRetry={() => void query.refetch()} error={query.error} />;
  if (query.isLoading || isLoading) return <LoadingState />;

  const noBaseline = !ring
    ? `Ring ${ringId} has no record ${asOf ? `up to ${formatUtc(asOf)}` : "yet"}, so there is nothing to compare.`
    : runIsLater
      ? `No AFCE run up to ${formatUtc(asOf)}. A scenario needs a baseline run.`
      : !runId && runsUnavailable
        ? `Unavailable: no baseline run, because ${runsUnavailable}`
        : !runId
        ? "This case has no AFCE run, so there is no baseline to compare with."
        : null;
  const active = scenarios.find((s) => s.request.scenario_id === scenarioId) ?? null;
  const accounts = base.all.nodes.map((n) => n.id).sort();
  const toggleExpand = (id: string) => setExpanded(id, !base.around.expanded.has(id));

  const onSubmit = (req: CounterfactualRequest) => {
    submit.mutate(req);
    setScenario(req.scenario_id);
  };

  return (
    <div className="grid h-full grid-cols-[260px_minmax(0,1fr)] gap-3 p-3">
      <div className="flex min-h-0 flex-col gap-3">
        <Panel title="New scenario" className="max-h-[55%]">
          {noBaseline || !runId ? (
            <div className="space-y-2 p-3 text-xs text-fg-muted"><p>{noBaseline}</p><SnapshotsRetry /></div>
          ) : (
            <ScenarioBuilder key={`${caseId}/${runId}`} runId={runId} accounts={accounts} ringSet={base.ringSet} next={() => nextScenarioId(qc)} onSubmit={onSubmit} />
          )}
        </Panel>
        <Panel title={`Scenarios · ${caseId}`} className="min-h-0 flex-1">
          <ScenarioList scenarios={scenarios} activeId={active?.request.scenario_id ?? null} runId={runId} onPick={setScenario} />
        </Panel>
      </div>

      <div className="grid min-h-0 grid-cols-2 grid-rows-[minmax(0,1fr)_auto] gap-3">
        <Panel
          title={runId ? `Baseline · ${runId}` : "Baseline"}
          className="min-h-0"
          actions={<ProvenanceBadge kind="attributed">Never changed</ProvenanceBadge>}
        >
          {noBaseline || !runId ? (
            <EmptyState title="No baseline" hint={noBaseline ?? undefined} />
          ) : baseAllocations.isError ? (
            <ErrorState what={`baseline run ${runId}`} onRetry={() => void baseAllocations.refetch()} error={baseAllocations.error} />
          ) : baseAllocations.isLoading ? (
            <LoadingState label={`Loading baseline run ${runId}…`} />
          ) : asTable ? (
            <TransfersTable graph={base.graph} label={`Transfers in baseline run ${runId}`} />
          ) : (
            <CaseGraph
              graph={base.graph}
              positions={base.forcePositions}
              mode="flow"
              highlight={null}
              ringAccounts={base.ringSet}
              hidden={base.around.hidden}
              fitKey={`prism/baseline/${ringId}/${runId}`}
              onToggleExpand={toggleExpand}
              label={`Baseline run ${runId}`}
            />
          )}
        </Panel>

        <Panel
          title={active ? `Hypothetical · ${active.request.scenario_id}` : "Hypothetical"}
          className="min-h-0 border-2 border-dashed border-simulated"
          actions={<ProvenanceBadge kind="simulated">{HYPOTHETICAL}</ProvenanceBadge>}
        >
          <HypotheticalSide
            scenario={active}
            runId={runId}
            base={base.graph}
            positions={base.forcePositions}
            ringSet={base.ringSet}
            hidden={base.around.hidden}
            asTable={asTable}
            onToggleExpand={toggleExpand}
          />
        </Panel>

        <PrismKey asTable={asTable} onToggle={() => setAsTable((v) => !v)} />
      </div>
    </div>
  );
}

/** Pick accounts, review exactly what will be sent, then submit. */
function ScenarioBuilder({
  runId,
  accounts,
  ringSet,
  next,
  onSubmit,
}: {
  runId: string;
  accounts: string[];
  ringSet: ReadonlySet<string>;
  next: () => string;
  onSubmit: (req: CounterfactualRequest) => void;
}) {
  const [picked, setPicked] = useState<ReadonlySet<string>>(new Set());
  const [review, setReview] = useState<CounterfactualRequest | null>(null);
  const reviewRef = useRef<HTMLDivElement>(null);
  const pickRef = useRef<HTMLFormElement>(null);
  const moved = useRef(false);

  // Keep the keyboard focus on the step that is showing.
  useEffect(() => {
    if (!moved.current) return;
    (review ? reviewRef.current : pickRef.current)?.focus();
  }, [review]);

  if (review) {
    return (
      <div ref={reviewRef} tabIndex={-1} role="group" aria-label="Review request" className="space-y-2 p-3 text-xs outline-none">
        <p className="text-fg">This request will be sent:</p>
        <dl className="space-y-1 font-mono">
          <Field k="scenario_id" v={review.scenario_id} />
          <Field k="run_id" v={review.run_id} />
          <Field k="excluded_account_ids" v={review.excluded_account_ids.join(", ")} />
        </dl>
        <p className="text-fg-muted">
          The scenario ID is made in the browser (awaiting H-012). Results come from synthetic fixtures. A selection without one shows
          Unavailable.
        </p>
        <div className="flex gap-2">
          <Button
            size="sm"
            onClick={() => {
              moved.current = true;
              onSubmit(review);
              setPicked(new Set());
              setReview(null);
            }}
          >
            Submit scenario
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => {
              moved.current = true;
              setReview(null);
            }}
          >
            Back
          </Button>
        </div>
      </div>
    );
  }

  const toggle = (id: string) =>
    setPicked((p) => {
      const n = new Set(p);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });

  return (
    <form
      ref={pickRef}
      tabIndex={-1}
      aria-label="Pick accounts to exclude"
      className="flex h-full min-h-0 flex-col gap-2 p-3 text-xs outline-none"
      onSubmit={(e) => {
        e.preventDefault();
        if (picked.size === 0) return;
        moved.current = true;
        setReview({ schema_version: "1.0.0", scenario_id: next(), run_id: runId, excluded_account_ids: [...picked].sort() });
      }}
    >
      <fieldset className="min-h-0 overflow-auto">
        <legend className="mb-1 text-fg">Accounts to exclude from run {runId}</legend>
        {accounts.map((id) => (
          <label key={id} className="flex items-center gap-2 py-0.5 font-mono">
            <input type="checkbox" aria-label={ringSet.has(id) ? `${id}, in ring` : id} checked={picked.has(id)} onChange={() => toggle(id)} />
            {id}
            {ringSet.has(id) && <span className="font-serif text-fg-muted">in ring</span>}
          </label>
        ))}
      </fieldset>
      <Button type="submit" size="sm" disabled={picked.size === 0}>Review request</Button>
    </form>
  );
}

function Field({ k, v }: { k: string; v: string }) {
  return (
    <div className="flex justify-between gap-2">
      <dt className="text-fg-muted">{k}</dt>
      <dd className="text-right">{v}</dd>
    </div>
  );
}

/** What a scenario's row says about it. Never a result the source did not supply. */
export function scenarioState(s: CounterfactualScenario): string {
  if (s.status === "pending" || s.status === "idle") return "Waiting for the result";
  if (s.status === "error" || !s.outcome) return "Request failed";
  if (s.outcome.kind === "unavailable") return "Unavailable";
  if (s.outcome.kind === "ignored") return "Result ignored";
  return `Result · simulated run ${s.outcome.result.simulated_run_id}`;
}

function ScenarioList({
  scenarios,
  activeId,
  runId,
  onPick,
}: {
  scenarios: CounterfactualScenario[];
  activeId: string | null;
  runId: string | null;
  onPick: (id: string) => void;
}) {
  if (scenarios.length === 0) return <p className="p-3 text-xs text-fg-muted">No scenarios on this case yet.</p>;
  return (
    <ul className="h-full space-y-1 overflow-auto p-2 text-xs" aria-label="Scenarios">
      {[...scenarios].reverse().map((s) => {
        const id = s.request.scenario_id;
        return (
          <li key={id}>
            <button
              type="button"
              aria-pressed={id === activeId}
              onClick={() => onPick(id)}
              className={cn(
                "w-full rounded border px-2 py-1 text-left",
                id === activeId ? "border-simulated bg-simulated/10" : "border-border hover:bg-surface-2",
              )}
            >
              <span className="block font-mono text-fg">{id}</span>
              <span className="block text-fg-muted">
                Excludes {s.request.excluded_account_ids.join(", ")} · run {s.request.run_id}
                {s.request.run_id !== runId && " (not the baseline now)"}
              </span>
              <span className="block">{scenarioState(s)}</span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}

interface SideProps {
  base: GraphVM;
  positions: Positions;
  ringSet: ReadonlySet<string>;
  hidden: ReadonlyMap<string, number>;
  asTable: boolean;
  onToggleExpand: (id: string) => void;
}

function HypotheticalSide({ scenario, runId, ...side }: SideProps & { scenario: CounterfactualScenario | null; runId: string | null }) {
  if (!scenario) return <EmptyState title="No scenario shown" hint="Pick accounts to exclude, review the request and submit it." />;
  const { request, outcome } = scenario;
  const id = request.scenario_id;
  if (request.run_id !== runId) {
    return (
      <EmptyState
        title={`Scenario ${id} belongs to run ${request.run_id}`}
        hint={`The baseline shows ${runId ? `run ${runId}` : "no run"} now. A hypothetical is only shown against the run it was submitted with.`}
      />
    );
  }
  if (scenario.status === "pending" || scenario.status === "idle") return <LoadingState label={`Waiting for the result of ${id}…`} />;
  if (scenario.status === "error" || !outcome) {
    return <EmptyState title={`The request for ${id} failed`} hint="Nothing is shown. Submit the selection again as a new scenario." />;
  }
  if (outcome.kind === "ignored") {
    return <EmptyState title="Result ignored" hint={`It arrived after ${outcome.reason}, so it is not shown against another case or run.`} />;
  }
  if (outcome.kind === "unavailable") {
    return (
      <EmptyState
        title="Unavailable"
        hint={`No counterfactual result for run ${request.run_id} excluding ${request.excluded_account_ids.join(", ")}. Nothing is drawn rather than a made-up graph.`}
      />
    );
  }
  return <Hypothetical request={request} result={outcome.result} {...side} />;
}

/** Marks for the hypothetical graph: text badges, so colour is never the only channel. */
export function scenarioMarks(scenarioId: string, excluded: string[], affected: string[]): Map<string, AccountMark> {
  const marks = new Map<string, AccountMark>();
  for (const id of affected) marks.set(id, { badge: "AFF", label: `listed as affected in scenario ${scenarioId}`, tone: "simulated" });
  for (const id of excluded) {
    const label = affected.includes(id) ? `excluded and listed as affected in scenario ${scenarioId}` : `excluded in scenario ${scenarioId}`;
    marks.set(id, { badge: "EXCL", label, tone: "simulated" });
  }
  return marks;
}

function Hypothetical({
  request,
  result,
  base,
  positions,
  ringSet,
  hidden,
  asTable,
  onToggleExpand,
}: SideProps & { request: CounterfactualRequest; result: CounterfactualResult }) {
  const simulated = result.simulated_run_id;
  const run = useAfceResult(simulated);
  const allocations = useFlowAllocations(simulated);
  const graph = useMemo(() => (allocations.data ? withRun(base, allocations.data) : null), [base, allocations.data]);
  const marks = useMemo(
    () => scenarioMarks(request.scenario_id, request.excluded_account_ids, result.affected_account_ids),
    [request, result],
  );

  if (run.isError || allocations.isError) {
    return <ErrorState what={`simulated run ${simulated}`} onRetry={() => void Promise.all([run.refetch(), allocations.refetch()])} error={run.error ?? allocations.error} />;
  }
  if (run.isLoading || allocations.isLoading) return <LoadingState label={`Loading simulated run ${simulated}…`} />;
  if (!run.data || !graph) return <EmptyState title="Unavailable" hint={`Simulated run ${simulated} was not found.`} />;

  return (
    <div className="flex h-full flex-col">
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 border-b border-border px-3 py-1.5 text-xs" aria-label="Counterfactual result">
        <dt className="text-fg-muted">Simulated run</dt>
        <dd className="font-mono">{simulated}</dd>
        <dt className="text-fg-muted">Excluded</dt>
        <dd className="font-mono">{request.excluded_account_ids.join(", ")}</dd>
        <dt className="text-fg-muted">Affected, as supplied</dt>
        <dd className="font-mono">{result.affected_account_ids.length ? result.affected_account_ids.join(", ") : <Missing what="None listed" />}</dd>
        <dt className="text-fg-muted">Deltas</dt>
        <dd>
          <Missing what="Not supplied" />
        </dd>
      </dl>
      <div className="relative min-h-0 flex-1">
        {asTable ? (
          <TransfersTable graph={graph} label={`Transfers in simulated run ${simulated}`} />
        ) : (
          <CaseGraph
            graph={graph}
            positions={positions}
            mode="flow"
            highlight={null}
            ringAccounts={ringSet}
            hidden={hidden}
            fitKey={`prism/hypothetical/${request.scenario_id}`}
            onToggleExpand={onToggleExpand}
            label={`Hypothetical scenario ${request.scenario_id}, simulated run ${simulated}`}
            marks={marks}
            tone="simulated"
          />
        )}
      </div>
    </div>
  );
}

/** The graphs as tables: each transfer with its observed amount and what this run attributes to it. */
function TransfersTable({ graph, label }: { graph: GraphVM; label: string }) {
  const selection = useInvestigation((s) => s.selection);
  const select = useInvestigation((s) => s.select);
  return (
    <div className="h-full overflow-auto">
      <table className="w-full text-xs whitespace-nowrap" aria-label={label}>
        <thead className="sticky top-0 bg-surface text-left text-fg-muted">
          <tr>
            <th className="px-3 py-1 font-bold">Transfer</th>
            <th className="text-right font-bold">Observed</th>
            <th className="px-3 text-right font-bold">Attributed in this run</th>
          </tr>
        </thead>
        <tbody className="font-mono">
          {graph.edges.map((e) => (
            <tr key={e.id} className="border-t border-border">
              <td className="px-3 py-1">
                <button
                  type="button"
                  className="hover:underline"
                  aria-pressed={isSelected(selection, "transaction", e.id)}
                  onClick={() => select({ kind: "transaction", id: e.id })}
                >
                  {e.id}
                </button>
                <span className="block text-fg-muted">
                  {e.source} → {e.target}
                </span>
              </td>
              <td className="text-right">{formatMinor(e.observedMinor, e.currency)}</td>
              <td className="px-3 text-right">
                {e.allocatedMinor !== undefined ? (
                  formatMinor(e.allocatedMinor, e.currency)
                ) : e.allocationCount > 1 ? (
                  `${e.allocationCount} allocations, not added up`
                ) : (
                  <Missing what="Not attributed" />
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function PrismKey({ asTable, onToggle }: { asTable: boolean; onToggle: () => void }) {
  const { color } = useTokens();
  const line = (stroke: string, opacity = 1) => (
    <svg width="24" height="8" aria-hidden="true">
      <line x1="0" y1="4" x2="24" y2="4" stroke={stroke} strokeOpacity={opacity} strokeWidth="2" />
    </svg>
  );
  return (
    <div className="col-span-2 flex flex-wrap items-center gap-x-4 gap-y-0.5 rounded-lg border border-border bg-surface px-3 py-1.5 text-[11px] text-fg-muted">
      <Button size="sm" variant="outline" onClick={onToggle}>{asTable ? "Show graphs" : "Show tables"}</Button>
      <span className="flex items-center gap-1.5">{line(color.accent)}Attributed in the baseline run</span>
      <span className="flex items-center gap-1.5">{line(color.simulated)}Attributed in the simulated run</span>
      <span className="flex items-center gap-1.5">{line(color.unknown, 0.45)}Observed only</span>
      <span>EXCL: excluded in the scenario. AFF: listed as affected by the result.</span>
      <span>Account colour is the baseline's risk score. Hypothetical accounts have none: the result supplies no scores.</span>
      <span>{NO_DELTAS}</span>
    </div>
  );
}
