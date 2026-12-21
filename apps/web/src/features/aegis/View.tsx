import { ModulePlaceholder } from "@/components/panels/ModulePlaceholder";
export function AegisView() {
  return <ModulePlaceholder spec={{
    title: "Aegis — Bystander Protection", milestone: "M5", priority: "P0",
    purpose: "Exposure layer + panel (exposure_minor, run, evidence, review_required). Exposure is not involvement. Review action records status via backend; never freezes an account.",
    renderer: "Overlay on the shared case graph + panel",
    contracts: ["intelligence/bystander-assessment", "investigation/feedback"],
    gaps: ["Explicit reasons / legitimate-behaviour indicators", "Review/audit state payload"],
  }} />;
}
