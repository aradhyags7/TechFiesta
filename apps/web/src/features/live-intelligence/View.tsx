import { ModulePlaceholder } from "@/components/panels/ModulePlaceholder";
export function LiveIntelligenceView() {
  return <ModulePlaceholder spec={{
    title: "Live Intelligence", milestone: "M2", priority: "P0",
    purpose: "Activity charts (transactions by time, event rate, case counts) from backend aggregates, or explicitly labelled display-only counts.",
    renderer: "Apache ECharts (update series in place, never re-init)",
    contracts: ["domain/transaction", "investigation/case", "events: transactions.ingested, networks.candidate"],
    gaps: ["Aggregate metrics endpoint", "Event envelope JSON Schema and transport (WS vs SSE)"],
  }} />;
}
