/**
 * M7 · Benchmarks. AFCE search metrics for the open case's runs that the replay
 * has reached, exactly as engine/search-metrics supplies them. explored and
 * pruned share one axis (both counts); elapsed_ms has its own chart. A run with
 * no metrics is a gap marked Unavailable, never a zero. ML results and run
 * context have no contract yet, so they are Unavailable.
 */
import { SnapshotsRetry } from "@/components/feedback/SnapshotsRetry";
import { useQueries } from "@tanstack/react-query";
import { getSource } from "@/api/client";
import type { AfceResult, SearchMetrics } from "@/api/generated/contracts";
import { afceQuery, searchMetricsQuery } from "@/api/queries";
import { useCaseContext, type CaseRun } from "@/api/queries/caseContext";
import { EmptyState, ErrorState, LoadingState, Missing, ProvenanceBadge } from "@/components/feedback/Provenance";
import { Panel } from "@/components/ui/panel";
import { useReplayCursor } from "@/hooks/useVisibleTransactions";
import { useInvestigation } from "@/stores/investigation";
import { isReplaying, usePlayback } from "@/stores/playback";
import { useTokens } from "@/stores/theme";
import { formatUtc } from "@/utils/time";
import { CategoryBarChart } from "@/visualization/charts/CategoryBarChart";

export const ML_NOTE = "ML benchmark results (dataset, split, model, baseline, metrics): Unavailable (awaiting Harsh and Aradhya, H-016).";
export const CONTEXT_NOTE = "Run context (hardware, build, search settings): Unavailable (awaiting Aradhya, H-016).";

/** The case's runs whose analysed snapshot the replay has reached; all of them without a replay. */
export function runsAt(runs: CaseRun[], replaying: boolean, asOf: string | null): CaseRun[] {
  if (!replaying) return runs;
  return asOf ? runs.filter((r) => Date.parse(r.asOf) <= Date.parse(asOf)) : [];
}

export function BenchmarksView() {
  const caseId = useInvestigation((s) => s.caseId);
  const { seriesPalette } = useTokens();
  const ctx = useCaseContext(caseId);
  const status = usePlayback((s) => s.status);
  const asOf = useReplayCursor();
  const replaying = isReplaying({ status, asOf });
  const runs = runsAt(ctx.data?.runs ?? [], replaying, asOf);
  const metrics = useQueries({ queries: runs.map((r) => searchMetricsQuery(r.runId)) });
  const results = useQueries({ queries: runs.map((r) => afceQuery(r.runId)) });

  if (!caseId) return <EmptyState title="No case open" hint="Open a case to see its AFCE search metrics." />;
  if (ctx.isError) return <ErrorState what="the case" onRetry={() => void ctx.refetch()} error={ctx.error} />;
  if (ctx.isLoading) return <LoadingState />;

  const failed = [...metrics, ...results].find((q) => q.isError);
  const loading = [...metrics, ...results].some((q) => q.isLoading);
  const fixture = getSource().mode === "fixture";
  const runsUnavailable = ctx.data?.runsUnavailable;
  const empty =
    runs.length === 0
      ? runsUnavailable
        ? `Unavailable: ${runsUnavailable}`
        : replaying
        ? `Unavailable: no AFCE run ${asOf ? `up to ${formatUtc(asOf)}` : "yet. No replay events received."}`
        : `Case ${caseId} has no AFCE run.`
      : null;
  const ids = runs.map((r) => r.runId);
  const m = metrics.map((q) => q.data ?? null);

  return (
    <div className="grid h-full grid-cols-[minmax(0,1fr)_300px] gap-3 overflow-auto p-3">
      <div className="flex min-h-0 flex-col gap-3">
        <Panel
          title={`AFCE search · ${caseId}${replaying ? ` · up to ${asOf ? formatUtc(asOf) : "—"}` : ""}`}
          actions={
            <>
              <ProvenanceBadge kind="observed">Supplied: engine/search-metrics</ProvenanceBadge>
              {fixture && <ProvenanceBadge kind="synthetic" />}
            </>
          }
        >
          {empty ? (
            <div className="space-y-2 p-3 text-sm"><p>{empty}</p><SnapshotsRetry /></div>
          ) : failed ? (
            <ErrorState what="search metrics" onRetry={() => void failed.refetch()} error={failed.error} />
          ) : loading ? (
            <LoadingState />
          ) : (
            <div className="grid grid-cols-2 gap-3 p-3">
              <figure className="flex h-72 flex-col rounded border border-border">
                <figcaption className="px-3 pt-2 text-xs text-fg-muted">Explored and pruned, per run (count)</figcaption>
                <div className="min-h-0 flex-1"><CategoryBarChart
                  label="Explored and pruned per run"
                  unit="count"
                  categories={ids}
                  series={[
                    { name: "explored", color: seriesPalette[0], values: m.map((x) => x?.explored ?? null) },
                    { name: "pruned", color: seriesPalette[1], values: m.map((x) => x?.pruned ?? null) },
                  ]}
                /></div>
              </figure>
              <figure className="flex h-72 flex-col rounded border border-border">
                <figcaption className="px-3 pt-2 text-xs text-fg-muted">Elapsed time, per run (ms)</figcaption>
                <div className="min-h-0 flex-1"><CategoryBarChart
                  label="Elapsed time per run"
                  unit="ms"
                  categories={ids}
                  series={[{ name: "elapsed_ms", color: seriesPalette[0], values: m.map((x) => x?.elapsed_ms ?? null) }]}
                /></div>
              </figure>
            </div>
          )}
        </Panel>
        {!empty && !failed && !loading && <RunTable runs={runs} metrics={m} results={results.map((q) => q.data ?? null)} />}
      </div>
      <div className="flex flex-col gap-3">
        <Panel title="ML benchmarks">
          <p className="p-3 text-xs"><Missing what={ML_NOTE} /></p>
        </Panel>
        <Panel title="Run context">
          <p className="p-3 text-xs"><Missing what={CONTEXT_NOTE} /></p>
        </Panel>
      </div>
    </div>
  );
}

function RunTable({ runs, metrics, results }: { runs: CaseRun[]; metrics: (SearchMetrics | null)[]; results: (AfceResult | null)[] }) {
  const n = (v: number | undefined) => (v === undefined ? <Missing /> : v.toLocaleString("en-IN"));
  return (
    <Panel title="Runs">
      <div className="overflow-auto p-3 text-xs">
        <table className="w-full" aria-label="AFCE runs and search metrics">
          <thead className="text-left text-fg-muted">
            <tr>
              <th className="font-bold">Run</th>
              <th className="font-bold">Snapshot</th>
              <th className="text-right font-bold">explored</th>
              <th className="text-right font-bold">pruned</th>
              <th className="text-right font-bold">elapsed_ms</th>
              <th className="pl-4 font-bold">budget_exhausted</th>
            </tr>
          </thead>
          <tbody className="font-mono">
            {runs.map((r, i) => {
              const res = results[i];
              return (
                <tr key={r.runId}>
                  <td>{r.runId}</td>
                  <td>{r.snapshotId} · {formatUtc(r.asOf)}</td>
                  <td className="text-right">{n(metrics[i]?.explored)}</td>
                  <td className="text-right">{n(metrics[i]?.pruned)}</td>
                  <td className="text-right">{n(metrics[i]?.elapsed_ms)}</td>
                  <td className="pl-4 font-serif">
                    {!res ? <Missing /> : res.budget_exhausted ? <ProvenanceBadge kind="incomplete">Yes: stopped at its search budget</ProvenanceBadge> : "No"}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}
