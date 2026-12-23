/**
 * Report route. Samruddhi owns src/features/reports/: DO NOT create or edit
 * files there. This file fetches investigation/report for the active case,
 * checks it against the contract and, once her component exists, passes the
 * checked report to it. Until then it only says whether a valid report is ready;
 * it never renders the summary or evidence itself (that is her view's job).
 */
import type { ComponentType } from "react";
import { getSource } from "@/api/client";
import type { Report } from "@/api/generated/contracts";
import { useReport } from "@/api/queries";
import { EmptyState, ErrorState, LoadingState, ProvenanceBadge } from "@/components/feedback/Provenance";
import { Panel } from "@/components/ui/panel";
import { useInvestigation } from "@/stores/investigation";
import { checkReport } from "@/utils/report";
import { formatUtc } from "@/utils/time";

/** The interface proposed to Samruddhi in HANDOFFS H-017. */
export interface ReportViewProps {
  caseId: string;
  report: Report;
}

/**
 * Her component, once its path and export are confirmed (H-017), e.g.
 * lazy(() => import("@/features/reports/...")). Null until then: no guessing.
 */
const ReportView = null as ComponentType<ReportViewProps> | null;

export const AWAITING = "Report view not mounted (awaiting Samruddhi, H-017).";

export function ReportMount() {
  const caseId = useInvestigation((s) => s.caseId);
  const report = useReport(caseId);

  if (!caseId) return <EmptyState title="No case open" hint="Open a case to see its report." />;
  if (report.isError) return <ErrorState what="the report" onRetry={() => void report.refetch()} error={report.error} />;
  if (report.isLoading) return <LoadingState />;

  const checked = report.data ? checkReport(report.data, caseId) : null;
  if (checked?.ok && ReportView) return <ReportView caseId={caseId} report={checked.report} />;

  return (
    <div className="h-full overflow-auto p-3">
      <Panel
        title={`Report · ${caseId}`}
        className="mx-auto max-w-2xl"
        actions={getSource().mode === "fixture" ? <ProvenanceBadge kind="synthetic" /> : undefined}
      >
        <div className="space-y-3 p-4 text-sm">
          <p className="text-fg-muted">{AWAITING}</p>
          {!checked ? (
            <p role="status">No report supplied for {caseId}.</p>
          ) : checked.ok ? (
            <div role="status" className="space-y-3">
              <p className="text-xs text-fg-muted">
                Generated {formatUtc(checked.report.generated_at, { withDate: true })} ·{" "}
                {checked.report.evidence_ids.length} evidence{" "}
                {checked.report.evidence_ids.length === 1 ? "ID" : "IDs"}
              </p>
              <p className="leading-relaxed">{checked.report.summary}</p>
              {checked.report.evidence_ids.length > 0 && (
                <ul className="flex flex-wrap gap-1.5 font-mono text-xs">
                  {checked.report.evidence_ids.map((id) => (
                    <li key={id} className="rounded border border-line px-2 py-0.5">
                      {id}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          ) : (
            <div role="alert" className="space-y-1">
              <p>The supplied report for {caseId} fails the investigation/report check, so it will not be passed on:</p>
              <ul className="list-disc pl-5 font-mono text-xs text-review">
                {checked.problems.map((p) => <li key={p}>{p}</li>)}
              </ul>
            </div>
          )}
        </div>
      </Panel>
    </div>
  );
}
