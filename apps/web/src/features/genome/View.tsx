import { ModulePlaceholder } from "@/components/panels/ModulePlaceholder";
export function GenomeView() {
  return <ModulePlaceholder spec={{
    title: "Genome — Fund-Flow DNA", milestone: "M7", priority: "P1",
    purpose: "Compare ring descriptors (aligned bars preferred) and open matches. Similarity is a lead, not a common-operator probability. No frontend similarity search.",
    renderer: "D3",
    contracts: ["intelligence/fingerprint"],
    gaps: ["Descriptor feature names/scales", "Similarity score + retrieval protocol"],
  }} />;
}
