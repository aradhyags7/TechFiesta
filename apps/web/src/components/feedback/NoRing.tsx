/**
 * What a ring view shows when it has no ring: no case open, the case still opening,
 * a case the source does not have, or an open case whose record names no candidate
 * ring (its ring_ids is empty). Only the first one is "No case open".
 */
import { useEffect } from "react";
import { useCaseContext } from "@/api/queries/caseContext";
import { useInvestigation } from "@/stores/investigation";
import { EmptyState, ErrorState, LoadingState } from "./Provenance";

export function NoRing({ caseId }: { caseId: string | null }) {
  const context = useCaseContext(caseId);
  const openCase = useInvestigation((s) => s.openCase);
  const found = context.data;
  // The case is open but its ring was never filled in (e.g. it was carried over a
  // source switch): fill it in from the case's own record.
  useEffect(() => {
    if (caseId && found?.ringId && found.caseId === caseId && useInvestigation.getState().caseId === caseId) {
      openCase({ ...found, openInspector: false });
    }
  }, [caseId, found, openCase]);

  if (!caseId) return <EmptyState title="No case open" hint="Open a case from the Command Center or Investigations." />;
  if (context.isError) return <ErrorState what={`case ${caseId}`} onRetry={() => void context.refetch()} error={context.error} />;
  if (found === null) return <EmptyState title={`Case ${caseId} was not found`} hint="The data source has no case with this ID." />;
  if (found && !found.ringId) {
    return (
      <EmptyState
        title={`Case ${caseId} names no candidate ring`}
        hint="Its record lists no ring (ring_ids is empty), so there is no ring to show here. That comes from the loaded data, not from this page."
      />
    );
  }
  return <LoadingState label={`Opening case ${caseId}…`} />;
}
