import { ModulePlaceholder } from "@/components/panels/ModulePlaceholder";
export function AfceView() {
  return <ModulePlaceholder spec={{
    title: "AFCE Fund-Flow Reconstruction", milestone: "M4", priority: "P0",
    purpose: "Layered temporal flow with observed vs attributed amounts kept separate, run status, explored/pruned/elapsed metrics and budget_exhausted flag. Never sum across alternative hypotheses.",
    renderer: "D3 + d3-sankey with ELK.js layered layout (time-expanded, acyclic)",
    contracts: ["engine/afce-result", "engine/flow-allocation", "engine/search-metrics", "investigation/evidence"],
    gaps: ["Branch-level trace events for step animation", "Explicit hypothesis grouping", "Incoming→outgoing matching for Sankey geometry"],
  }} />;
}
