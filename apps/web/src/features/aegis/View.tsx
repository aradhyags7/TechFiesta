/**
 * M5 · Aegis. The case graph at the replay cursor with an exposure layer, the
 * bystander assessments of the run, and a reviewer decision.
 *
 * Exposure is not involvement. An assessment belongs to a run, so it appears
 * only once the replay reaches the snapshot that run analysed. The decision is
 * sent as investigation/feedback, which can only name the case: the form says
 * so, and that no account action is taken.
 */
import { SnapshotsRetry } from "@/components/feedback/SnapshotsRetry";
import { useMemo, useState } from "react";
import { useBystanders } from "@/api/queries";
import { EmptyState, ErrorState, LoadingState, ProvenanceBadge } from "@/components/feedback/Provenance";
import { EXPOSURE_IS_NOT_INVOLVEMENT, ExposurePanel } from "@/components/panels/ExposurePanel";
import { Legend } from "@/components/panels/Legend";
import { Panel } from "@/components/ui/panel";
import { FeedbackForm } from "@/features/investigations/FeedbackForm";
import { useCaseAtCursor } from "@/hooks/useCaseAtCursor";
import { useCaseGraph } from "@/hooks/useCaseGraph";
import { useVisibleTransactions } from "@/hooks/useVisibleTransactions";
import { useInvestigation } from "@/stores/investigation";
import { formatMinor } from "@/utils/money";
import { formatUtc } from "@/utils/time";
import { CaseGraph } from "@/visualization/graph/CaseGraph";
import type { AccountMark } from "@/visualization/graph/G6CaseGraph";

export function AegisView() {
  const caseId = useInvestigation((s) => s.caseId);
  const mode = useInvestigation((s) => s.mode);
  const setExpanded = useInvestigation((s) => s.setExpanded);
  const { ringId, ring, isLoading, snapshotId, runId, runIsLater, asOf, runsUnavailable } = useCaseAtCursor();
  const { query, visible } = useVisibleTransactions();
  const bystanders = useBystanders(runId);
  const [reviewerId, setReviewerId] = useState("");

  const { graph, around, ringSet, forcePositions } = useCaseGraph({
    transactions: visible,
    ringId,
    ringAccounts: ring?.account_ids,
    snapshotId,
    runId,
    asOf,
  });
  const assessments = useMemo(() => (runId ? (bystanders.data ?? []) : []), [runId, bystanders.data]);
  const marks = useMemo(
    () =>
      new Map<string, AccountMark>(
        assessments.map((b) => [
          b.account_id,
          { badge: "exposure · review", label: `exposure ${formatMinor(b.exposure_minor, b.currency)}, review required` },
        ]),
      ),
    [assessments],
  );

  if (!caseId || !ringId) return <EmptyState title="No case open" hint="Open a case from the Command Center or Investigations." />;
  if (query.isError) return <ErrorState what="transactions" onRetry={() => void query.refetch()} error={query.error} />;
  if (query.isLoading || isLoading) return <LoadingState />;

  const accounts = assessments.map((b) => b.account_id);
  return (
    <div className="grid h-full grid-cols-[minmax(0,1fr)_minmax(320px,380px)] gap-3 p-3">
      <Panel
        title={ring ? `Exposure · snapshot ${snapshotId}` : `Exposure · ring ${ringId}`}
        className="min-h-0"
        actions={<ProvenanceBadge kind="incomplete">Incomplete: loaded data only</ProvenanceBadge>}
      >
        {!ring ? (
          <EmptyState
            title={`Ring ${ringId} has no record ${asOf ? `up to ${formatUtc(asOf)}` : "to show yet"}`}
            hint="It appears once the replay reaches a snapshot that contains it."
          />
        ) : (
          <div className="flex h-full flex-col">
            <div className="relative min-h-0 flex-1">
              <CaseGraph
                graph={graph}
                positions={forcePositions}
                mode={mode}
                highlight={null}
                ringAccounts={ringSet}
                hidden={around.hidden}
                fitKey={`aegis/${ringId}`}
                onToggleExpand={(id) => setExpanded(id, !around.expanded.has(id))}
                label={`Exposure in ring ${ringId}`}
                marks={marks}
              />
            </div>
            <Legend inline />
            <p className="px-3 pb-1.5 text-[11px] text-fg-muted">
              {marks.size > 0 ? (
                <><span className="text-bystander">exposure · review</span>: a bystander assessment in run {runId}. </>
              ) : (
                `No exposure marks: ${runId ? `run ${runId} has no bystander assessment` : runsUnavailable ? "the AFCE run is Unavailable" : "no AFCE run at the replay time"}. `
              )}
              {EXPOSURE_IS_NOT_INVOLVEMENT}
            </p>
          </div>
        )}
      </Panel>

      <div className="flex min-h-0 flex-col gap-3">
        <Panel title={runId ? `Bystander assessments · run ${runId}` : "Bystander assessments"} className="min-h-0 flex-1 overflow-auto">
          <div className="p-3">
            {runIsLater ? (
              <EmptyState title={`No AFCE run up to ${formatUtc(asOf)}`} hint="Assessments belong to a run. They appear once the replay reaches its snapshot." />
            ) : !runId && runsUnavailable ? (
              <EmptyState title="Unavailable: AFCE run" hint={runsUnavailable} action={<SnapshotsRetry />} />
            ) : !runId ? (
              <EmptyState title="No AFCE run for this case" hint="The case does not name its run yet (H-001)." />
            ) : bystanders.isLoading ? (
              <LoadingState label="Loading bystander assessments…" />
            ) : bystanders.isError ? (
              <ErrorState what="bystander assessments" onRetry={() => void bystanders.refetch()} error={bystanders.error} />
            ) : assessments.length === 0 ? (
              <EmptyState title={`No bystander assessment in run ${runId}`} />
            ) : (
              <ExposurePanel assessments={assessments} />
            )}
          </div>
        </Panel>
        {assessments.length > 0 && (
          <Panel title={`Reviewer decision for ${caseId}`} className="shrink-0">
            <FeedbackForm
              key={`aegis/${caseId}`}
              caseId={caseId}
              reviewerId={reviewerId}
              onReviewerId={setReviewerId}
              notOn={`bystander account${accounts.length === 1 ? "" : "s"} ${accounts.join(", ")}`}
              awaiting="Bystander review values are awaiting Shrikar (H-010)."
            />
          </Panel>
        )}
      </div>
    </div>
  );
}
