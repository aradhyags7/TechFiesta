/** M3 · Investigations. Case queue, the open case's evidence and transfers, and the reviewer's decision. */
import { useMemo, useState } from "react";
import { useCase, useCases, useEvidence } from "@/api/queries";
import { EmptyState, ErrorState, LoadingState } from "@/components/feedback/Provenance";
import { EvidenceList } from "@/components/panels/EvidenceList";
import { CaseTable } from "@/components/tables/CaseTable";
import { TransactionTable } from "@/components/tables/TransactionTable";
import { Button } from "@/components/ui/button";
import { Panel } from "@/components/ui/panel";
import { useOpenCase } from "@/hooks/useOpenCase";
import { useVisibleTransactions } from "@/hooks/useVisibleTransactions";
import { useInvestigation } from "@/stores/investigation";
import { resolveRefs } from "@/utils/references";
import { FeedbackForm } from "./FeedbackForm";

const NONE: string[] = [];

export function InvestigationsView() {
  const cases = useCases();
  const caseId = useInvestigation((s) => s.caseId);
  const openCase = useOpenCase();
  const [reviewerId, setReviewerId] = useState("");

  return (
    <div className="grid h-full grid-cols-[minmax(300px,2fr)_3fr] gap-3 p-3">
      <Panel title={cases.data ? `Cases (${cases.data.length} loaded)` : "Cases"}>
        {cases.isLoading ? (
          <LoadingState />
        ) : cases.isError ? (
          <ErrorState what="cases" onRetry={() => void cases.refetch()} error={cases.error} />
        ) : cases.data?.length ? (
          <CaseTable cases={cases.data} onOpen={openCase} />
        ) : (
          <EmptyState title="No cases in the queue" />
        )}
      </Panel>
      {caseId ? (
        <div className="flex min-h-0 min-w-0 flex-col gap-3">
          <CaseRecords caseId={caseId} />
          <Panel title={`Reviewer decision for ${caseId}`} className="shrink-0">
            <FeedbackForm key={caseId} caseId={caseId} reviewerId={reviewerId} onReviewerId={setReviewerId} />
          </Panel>
        </div>
      ) : (
        <Panel><EmptyState title="No case open" hint="Pick a case on the left." /></Panel>
      )}
    </div>
  );
}

function CaseRecords({ caseId }: { caseId: string }) {
  const evidenceIds = useCase(caseId).data?.evidence_ids ?? NONE;
  const evidence = useEvidence(evidenceIds).data;
  const { query, visible, asOf } = useVisibleTransactions();
  const selection = useInvestigation((s) => s.selection);
  const openCase = useOpenCase();

  // The case record names no transfers itself, so these are the ones its evidence refers to.
  const { rows, missing } = useMemo(() => {
    const known = (evidence ?? []).filter((e) => !asOf || e.observed_at <= asOf);
    const ids = [...new Set(known.flatMap((e) => e.transaction_ids))];
    const refs = resolveRefs(ids, visible, (t) => t.transaction_id);
    return { rows: refs.resolved.sort((a, b) => a.timestamp.localeCompare(b.timestamp)), missing: refs.missing };
  }, [evidence, visible, asOf]);
  const highlight = useMemo(
    () => new Set(selection.kind === "evidence" ? evidence?.find((e) => e.evidence_id === selection.id)?.transaction_ids : []),
    [selection, evidence],
  );

  return (
    <>
      <Panel
        title={`Evidence for ${caseId}`}
        className="shrink-0"
        actions={<Button size="sm" onClick={() => openCase(caseId, "/explorer")}>Open in Network Explorer</Button>}
      >
        <div className="max-h-40 overflow-auto p-3"><EvidenceList ids={evidenceIds} /></div>
      </Panel>
      <Panel title="Transfers named by this evidence" className="min-h-32 flex-1">
        {query.isLoading ? (
          <LoadingState />
        ) : query.isError ? (
          <ErrorState what="transactions" onRetry={() => void query.refetch()} error={query.error} />
        ) : (
          <div className="flex h-full flex-col">
            {missing.length > 0 && (
              <p className="border-b border-border px-3 py-1 font-mono text-xs text-review">{missing.join(", ")} · unresolved reference</p>
            )}
            <div className="min-h-0 flex-1">
              {rows.length > 0 ? <TransactionTable rows={rows} highlightIds={highlight} /> : <EmptyState title="No transfers to show" />}
            </div>
          </div>
        )}
      </Panel>
    </>
  );
}
