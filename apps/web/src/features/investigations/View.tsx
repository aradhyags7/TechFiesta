import { ModulePlaceholder } from "@/components/panels/ModulePlaceholder";
export function InvestigationsView() {
  return <ModulePlaceholder spec={{
    title: "Investigations", milestone: "M3", priority: "P0",
    purpose: "Full investigation queue with case status/history, evidence search, transaction table and human feedback (agreed API, show acknowledgement).",
    renderer: "TanStack Virtual tables + shared inspector",
    contracts: ["investigation/case", "investigation/evidence", "investigation/feedback", "investigation/audit-event"],
    gaps: ["Case list/pagination endpoint not published", "Case → run_id link not in case schema", "Case history/audit list endpoint not published"],
  }} />;
}
