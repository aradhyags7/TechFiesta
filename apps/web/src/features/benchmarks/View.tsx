import { ModulePlaceholder } from "@/components/panels/ModulePlaceholder";
export function BenchmarksView() {
  return <ModulePlaceholder spec={{
    title: "Benchmarks", milestone: "M7", priority: "P1",
    purpose: "AFCE runtime (explored, pruned, elapsed_ms, budget_exhausted) and supplied ML metrics with dataset/split/model/baseline. Missing values render as unavailable. No invented numbers.",
    renderer: "Apache ECharts",
    contracts: ["engine/search-metrics", "engine/afce-result"],
    gaps: ["ML benchmark results payload", "Hardware/run context"],
  }} />;
}
