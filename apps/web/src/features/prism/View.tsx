import { ModulePlaceholder } from "@/components/panels/ModulePlaceholder";
export function PrismView() {
  return <ModulePlaceholder spec={{
    title: "Prism — Counterfactual Investigation", milestone: "M6", priority: "P0",
    purpose: "Side-by-side baseline vs hypothetical graph. Select accounts to exclude, submit, show progress. Hypothetical badge everywhere; baseline never modified; stale results ignored.",
    renderer: "AntV G6 ×2 with linked camera/selection",
    contracts: ["engine/counterfactual-request", "engine/counterfactual-result"],
    gaps: ["Delta/impact metrics payload (result only has run IDs + affected accounts)", "Job progress/cancel API"],
  }} />;
}
