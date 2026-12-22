/**
 * The state of one AFCE run, as supplied. A missing metric says "Unavailable",
 * never 0. A run whose search budget ran out is marked partial.
 */
import type { AfceResult, SearchMetrics } from "@/api/generated/contracts";
import { Missing, ProvenanceBadge } from "@/components/feedback/Provenance";
import { Badge } from "@/components/ui/badge";
import { formatUtc } from "@/utils/time";

export function RunStatus({
  result,
  metrics,
  metricsLoading,
  snapshotAsOf,
}: {
  result: AfceResult;
  metrics: SearchMetrics | null | undefined;
  metricsLoading: boolean;
  snapshotAsOf: string | null;
}) {
  const metric = (value: number | undefined, unit = "") =>
    value !== undefined ? `${value.toLocaleString("en-IN")}${unit}` : <Missing what={metricsLoading ? "Loading…" : "Unavailable"} />;
  return (
    <section aria-label="Run status" className="rounded-lg border border-border bg-surface px-3 py-2 text-xs">
      <dl className="flex flex-wrap items-center gap-x-6 gap-y-1.5">
        <Field k="run_id" v={result.run_id} />
        <Field k="snapshot_id" v={`${result.snapshot_id}${snapshotAsOf ? ` · ${formatUtc(snapshotAsOf)}` : ""}`} />
        <Field k="explored" v={metric(metrics?.explored)} />
        <Field k="pruned" v={metric(metrics?.pruned)} />
        <Field k="elapsed_ms" v={metric(metrics?.elapsed_ms, " ms")} />
        <Field k="budget_exhausted" v={String(result.budget_exhausted)} />
        <div className="ml-auto">
          {result.budget_exhausted ? (
            <ProvenanceBadge kind="incomplete">Partial run: search budget exhausted</ProvenanceBadge>
          ) : (
            <Badge tone="neutral">Search finished within budget</Badge>
          )}
        </div>
      </dl>
    </section>
  );
}

function Field({ k, v }: { k: string; v: React.ReactNode }) {
  return (
    <div className="flex items-baseline gap-1.5">
      <dt className="text-fg-muted">{k}</dt>
      <dd className="font-mono">{v}</dd>
    </div>
  );
}
