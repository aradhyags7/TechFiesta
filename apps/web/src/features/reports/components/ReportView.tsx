/**
 * Samruddhi · Report presentation view (H-017).
 * Printable, judge-ready investigation dossier built strictly from supplied,
 * contract-validated case, ring, role, AFCE, Aegis, and evidence records.
 * Explicitly flags unresolved or unavailable data and never fabricates values.
 */
import { useMemo } from "react";
import { getSource } from "@/api/client";
import type { FlowAllocation, Report } from "@/api/generated/contracts";
import {
  useAccountRoles,
  useBystanders,
  useCandidateRings,
  useCase,
  useEvidence,
  useFlowAllocations,
  useSearchMetrics,
} from "@/api/queries";
import { ErrorState, LoadingState, ProvenanceBadge } from "@/components/feedback/Provenance";
import { Button } from "@/components/ui/button";
import { Panel } from "@/components/ui/panel";
import { useInvestigation } from "@/stores/investigation";
import { formatMinor } from "@/utils/money";
import { formatUtc } from "@/utils/time";

export interface ReportViewProps {
  caseId: string;
  report: Report;
}

type AllocationWithObserved = FlowAllocation & { observed_minor?: number; attributed_minor?: number };

export function ReportView({ caseId, report }: ReportViewProps) {
  const activeRunId = useInvestigation((s) => s.runId);
  const activeSnapshotId = useInvestigation((s) => s.snapshotId);
  const activeRingId = useInvestigation((s) => s.ringId);

  const caseQuery = useCase(caseId);
  const ringsQuery = useCandidateRings(activeSnapshotId ?? undefined);
  const rolesQuery = useAccountRoles(activeRingId, activeSnapshotId);
  const metricsQuery = useSearchMetrics(activeRunId);
  const allocationsQuery = useFlowAllocations(activeRunId);
  const bystandersQuery = useBystanders(activeRunId);
  const evidence = useEvidence(report.evidence_ids);

  const caseRings = useMemo(() => {
    const ids = new Set(caseQuery.data?.ring_ids ?? []);
    if (ids.size === 0) return [];
    return (ringsQuery.data ?? []).filter((r) => ids.has(r.ring_id));
  }, [caseQuery.data, ringsQuery.data]);

  const evidenceById = useMemo(() => {
    const map = new Map<string, NonNullable<typeof evidence.data>[number]>();
    for (const item of evidence.data ?? []) {
      map.set(item.evidence_id, item);
    }
    return map;
  }, [evidence.data]);

  const missingIds = useMemo(
    () => report.evidence_ids.filter((id) => !evidenceById.has(id)),
    [report.evidence_ids, evidenceById],
  );

  const sortedRoles = useMemo(
    () => [...(rolesQuery.data ?? [])].sort((a, b) => b.confidence - a.confidence || a.account_id.localeCompare(b.account_id)),
    [rolesQuery.data],
  );

  const exportJson = () => {
    const payload = {
      case_id: caseId,
      run_id: activeRunId,
      snapshot_id: activeSnapshotId,
      report,
      candidate_rings: caseRings,
      account_roles: sortedRoles,
      search_metrics: metricsQuery.data ?? null,
      flow_allocations: allocationsQuery.data ?? [],
      bystander_assessments: bystandersQuery.data ?? [],
      resolved_evidence: evidence.data ?? [],
      unresolved_evidence_ids: missingIds,
    };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `stratum-report-${caseId}.json`;
    link.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="h-full overflow-auto p-3 print:overflow-visible print:p-0">
      <Panel
        title={`Investigation report · ${caseId}`}
        className="mx-auto max-w-4xl print:max-w-none print:border-0"
        actions={
          <div className="flex items-center gap-2 print:hidden">
            {getSource().mode === "fixture" ? (
              <ProvenanceBadge kind="synthetic" />
            ) : (
              <ProvenanceBadge kind="observed">Supplied report</ProvenanceBadge>
            )}
            <Button size="sm" variant="outline" onClick={exportJson}>
              Export JSON
            </Button>
            <Button size="sm" onClick={() => window.print()}>
              Print report
            </Button>
          </div>
        }
      >
        <div className="space-y-6 p-5 text-sm">
          {/* 1. Executive Summary */}
          <section className="space-y-2 border-b border-border pb-4">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-fg-muted">
              <span>
                Case <span className="font-mono text-fg">{caseId}</span>
                {caseQuery.data?.status && (
                  <> · Status <span className="font-mono uppercase text-fg">{caseQuery.data.status}</span></>
                )}
                {activeRunId && (
                  <> · Run <span className="font-mono text-fg">{activeRunId}</span></>
                )}
              </span>
              <span>Generated {formatUtc(report.generated_at, { withDate: true })}</span>
            </div>
            <h2 className="text-xs font-semibold uppercase tracking-wide text-fg-muted">Executive summary</h2>
            <p className="leading-relaxed text-fg">{report.summary}</p>
            {metricsQuery.data && (
              <div className="mt-2 grid grid-cols-2 gap-2 pt-1 text-xs sm:grid-cols-4">
                <div className="rounded border border-border bg-surface-2 px-3 py-2">
                  <div className="text-fg-muted">States explored</div>
                  <div className="font-mono text-sm text-fg">{metricsQuery.data.explored.toLocaleString("en")}</div>
                </div>
                <div className="rounded border border-border bg-surface-2 px-3 py-2">
                  <div className="text-fg-muted">States pruned</div>
                  <div className="font-mono text-sm text-fg">{metricsQuery.data.pruned.toLocaleString("en")}</div>
                </div>
                <div className="rounded border border-border bg-surface-2 px-3 py-2">
                  <div className="text-fg-muted">AFCE elapsed</div>
                  <div className="font-mono text-sm text-fg">{metricsQuery.data.elapsed_ms} ms</div>
                </div>
                <div className="rounded border border-border bg-surface-2 px-3 py-2">
                  <div className="text-fg-muted">Evidence IDs</div>
                  <div className="font-mono text-sm text-fg">{report.evidence_ids.length}</div>
                </div>
              </div>
            )}
          </section>

          {/* 2. Candidate Rings */}
          <section className="space-y-2 border-b border-border pb-4">
            <h2 className="text-xs font-semibold uppercase tracking-wide text-fg-muted">
              Candidate rings ({caseRings.length})
            </h2>
            {caseRings.length === 0 ? (
              <p className="text-xs text-fg-muted">No candidate ring details supplied for this snapshot.</p>
            ) : (
              <div className="overflow-x-auto rounded border border-border">
                <table className="w-full border-collapse text-left text-xs">
                  <thead className="border-b border-border bg-surface-2 text-fg-muted">
                    <tr>
                      <th className="px-3 py-2 font-medium">Ring ID</th>
                      <th className="px-3 py-2 font-medium">Accounts</th>
                      <th className="px-3 py-2 font-medium">ML score</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {caseRings.map((ring) => (
                      <tr key={ring.ring_id}>
                        <td className="break-all px-3 py-2 font-mono">{ring.ring_id}</td>
                        <td className="px-3 py-2 font-mono">{ring.account_ids.length}</td>
                        <td className="px-3 py-2 font-mono">{ring.score.toFixed(2)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          {/* 3. Spectra Account Roles */}
          <section className="space-y-2 border-b border-border pb-4">
            <h2 className="text-xs font-semibold uppercase tracking-wide text-fg-muted">
              Spectra predicted roles ({sortedRoles.length})
            </h2>
            {rolesQuery.isLoading ? (
              <LoadingState label="Loading account roles…" />
            ) : sortedRoles.length === 0 ? (
              <p className="text-xs text-fg-muted">No role records supplied for the active ring and snapshot.</p>
            ) : (
              <div className="overflow-x-auto rounded border border-border">
                <table className="w-full border-collapse text-left text-xs">
                  <thead className="border-b border-border bg-surface-2 text-fg-muted">
                    <tr>
                      <th className="px-3 py-2 font-medium">Account ID</th>
                      <th className="px-3 py-2 font-medium">Predicted role</th>
                      <th className="px-3 py-2 font-medium">Confidence</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {sortedRoles.map((r) => (
                      <tr key={`${r.ring_id}-${r.account_id}`}>
                        <td className="px-3 py-2 font-mono">{r.account_id}</td>
                        <td className="px-3 py-2 font-mono capitalize">{r.role.replace(/_/g, " ")}</td>
                        <td className="px-3 py-2 font-mono">{r.confidence.toFixed(2)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          {/* 4. AFCE Flow Allocations */}
          <section className="space-y-2 border-b border-border pb-4">
            <h2 className="text-xs font-semibold uppercase tracking-wide text-fg-muted">
              AFCE flow allocations ({(allocationsQuery.data ?? []).length})
            </h2>
            {allocationsQuery.isLoading ? (
              <LoadingState label="Loading flow allocations…" />
            ) : (allocationsQuery.data ?? []).length === 0 ? (
              <p className="text-xs text-fg-muted">No attributed flow allocations supplied for this run.</p>
            ) : (
              <div className="overflow-x-auto rounded border border-border">
                <table className="w-full border-collapse text-left text-xs">
                  <thead className="border-b border-border bg-surface-2 text-fg-muted">
                    <tr>
                      <th className="px-3 py-2 font-medium">Transaction ID</th>
                      <th className="px-3 py-2 font-medium">Observed amount</th>
                      <th className="px-3 py-2 font-medium">Attributed amount</th>
                      <th className="px-3 py-2 font-medium">Currency</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {(allocationsQuery.data as AllocationWithObserved[]).map((alloc) => (
                      <tr key={alloc.allocation_id}>
                        <td className="px-3 py-2 font-mono">{alloc.transaction_id}</td>
                        <td className="px-3 py-2 font-mono">
                          {typeof alloc.observed_minor === "number"
                            ? formatMinor(alloc.observed_minor, alloc.currency)
                            : "—"}
                        </td>
                        <td className="px-3 py-2 font-mono">
                          {formatMinor(alloc.amount_minor, alloc.currency)}
                        </td>
                        <td className="px-3 py-2 font-mono">{alloc.currency}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          {/* 5. Aegis Bystander Exposure */}
          <section className="space-y-2 border-b border-border pb-4">
            <h2 className="text-xs font-semibold uppercase tracking-wide text-fg-muted">
              Aegis bystander exposure ({(bystandersQuery.data ?? []).length})
            </h2>
            {bystandersQuery.isLoading ? (
              <LoadingState label="Loading bystander assessments…" />
            ) : (bystandersQuery.data ?? []).length === 0 ? (
              <p className="text-xs text-fg-muted">No bystander assessments supplied for this run.</p>
            ) : (
              <div className="overflow-x-auto rounded border border-border">
                <table className="w-full border-collapse text-left text-xs">
                  <thead className="border-b border-border bg-surface-2 text-fg-muted">
                    <tr>
                      <th className="px-3 py-2 font-medium">Account ID</th>
                      <th className="px-3 py-2 font-medium">Exposure</th>
                      <th className="px-3 py-2 font-medium">Review required</th>
                      <th className="px-3 py-2 font-medium">Evidence count</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {(bystandersQuery.data ?? []).map((b) => (
                      <tr key={b.account_id}>
                        <td className="px-3 py-2 font-mono">{b.account_id}</td>
                        <td className="px-3 py-2 font-mono">{formatMinor(b.exposure_minor, b.currency)}</td>
                        <td className="px-3 py-2 font-mono">{b.review_required ? "Yes" : "No"}</td>
                        <td className="px-3 py-2 font-mono">{b.evidence_ids.length}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          {/* 6. Evidence Ledger */}
          <section className="space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-xs font-semibold uppercase tracking-wide text-fg-muted">
                Evidence ledger ({report.evidence_ids.length}{" "}
                {report.evidence_ids.length === 1 ? "ID" : "IDs"})
              </h2>
              {missingIds.length > 0 && evidence.isSuccess && (
                <ProvenanceBadge kind="incomplete">
                  {missingIds.length} unresolved
                </ProvenanceBadge>
              )}
            </div>

            {report.evidence_ids.length === 0 ? (
              <p className="text-xs text-fg-muted">No evidence IDs listed in this report.</p>
            ) : evidence.isLoading ? (
              <LoadingState label="Resolving evidence records…" />
            ) : evidence.isError ? (
              <ErrorState
                what="evidence records"
                onRetry={() => void evidence.refetch()}
                error={evidence.error}
              />
            ) : (
              <div className="overflow-x-auto rounded border border-border">
                <table className="w-full border-collapse text-left text-xs">
                  <thead className="border-b border-border bg-surface-2 text-fg-muted">
                    <tr>
                      <th className="px-3 py-2 font-medium">Evidence ID</th>
                      <th className="px-3 py-2 font-medium">Status</th>
                      <th className="px-3 py-2 font-medium">Observed at</th>
                      <th className="px-3 py-2 font-medium">Transactions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {report.evidence_ids.map((id) => {
                      const rec = evidenceById.get(id);
                      return (
                        <tr key={id}>
                          <td className="break-all px-3 py-2 font-mono">{id}</td>
                          <td className="px-3 py-2">
                            {rec ? (
                              <span className="text-fg">Resolved</span>
                            ) : (
                              <span className="text-review">Unresolved</span>
                            )}
                          </td>
                          <td className="px-3 py-2 font-mono text-fg-muted">
                            {rec ? formatUtc(rec.observed_at, { withDate: true }) : "—"}
                          </td>
                          <td className="px-3 py-2 font-mono text-fg-muted">
                            {rec
                              ? rec.transaction_ids.length > 0
                                ? rec.transaction_ids.join(", ")
                                : "0 transfers"
                              : "Missing evidence record"}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>
      </Panel>
    </div>
  );
}
