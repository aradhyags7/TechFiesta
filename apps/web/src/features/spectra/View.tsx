import { ModulePlaceholder } from "@/components/panels/ModulePlaceholder";
export function SpectraView() {
  return <ModulePlaceholder spec={{
    title: "Spectra — Mule Role Discovery", milestone: "M5", priority: "P0",
    purpose: "Role overlay + legend with counts by ring/snapshot; unknown is visible and selectable; confidence is not a calibrated probability. (Role mode already works in the Legend.)",
    renderer: "Overlay on the shared case graph",
    contracts: ["intelligence/account-role"],
    gaps: ["Role history across snapshots"],
  }} />;
}
