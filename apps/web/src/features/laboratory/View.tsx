import { ModulePlaceholder } from "@/components/panels/ModulePlaceholder";
export function LaboratoryView() {
  return <ModulePlaceholder spec={{
    title: "Stratum Lab — Synthetic Financial Laboratory", milestone: "M6", priority: "P0",
    purpose: "Pick scenario, seed, event count; request generation (POST /api/v1/simulations, planned); show job lifecycle; replay controls; evaluation mode reveals withheld truth only after detection is captured.",
    renderer: "Forms + live graph (+ optional PixiJS transfer animation)",
    contracts: ["simulation/configuration", "simulation/scenario", "simulation/simulation-result", "simulation/ground-truth"],
    gaps: ["Job status endpoint", "Advanced scenario settings", "Approved evaluation endpoint"],
  }} />;
}
