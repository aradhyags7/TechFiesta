/**
 * Report route. Samruddhi owns src/features/reports/ — DO NOT create or edit
 * files there. When her component exists, import it here and pass the validated
 * investigation/report payload through the agreed interface.
 */
import { EmptyState } from "@/components/feedback/Provenance";
import { useInvestigation } from "@/stores/investigation";

export function ReportMount() {
  const caseId = useInvestigation((s) => s.caseId);
  return (
    <EmptyState
      title="Report view not mounted yet"
      hint={`Waiting for the report component from the reports owner. Active case: ${caseId ?? "none"}. The workstation will pass investigation/report for this case.`}
    />
  );
}
