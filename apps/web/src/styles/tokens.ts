/** JS mirror of the CSS tokens, for canvas/WebGL renderers that can't read CSS classes. */
import type { AccountRoleKind, NetworkLinkKind } from "@/api/generated/contracts";

export const color = {
  canvas: "#070b14",
  surface: "#0d1422",
  border: "#1e2a40",
  fg: "#e6edf7",
  fgMuted: "#8b9ab3",
  accent: "#2dd4bf",
  risk: "#f43f5e",
  review: "#f59e0b",
  inferred: "#a78bfa",
  bystander: "#34d399",
  unknown: "#64748b",
  simulated: "#c084fc",
} as const;

/**
 * Categorical series colours, dataviz dark slots 1-4 in fixed order. Checked with
 * the palette validator against `surface` (lightness, chroma, CVD, contrast all
 * pass). Each use pairs them with a legend or direct labels.
 */
export const seriesPalette = ["#338ced", "#e76624", "#00a888", "#d28e05"] as const;

/** Role mode legend. Each role also has a distinct glyph so color is never the only channel. */
export const roleStyle: Record<AccountRoleKind, { color: string; glyph: string; label: string }> = {
  collector: { color: color.risk, glyph: "▲", label: "Collector" },
  distributor: { color: color.risk, glyph: "◆", label: "Distributor" },
  pass_through: { color: color.review, glyph: "►", label: "Pass-through" },
  consolidator: { color: color.inferred, glyph: "●", label: "Consolidator" },
  exit: { color: "#fb7185", glyph: "■", label: "Exit" },
  coordinator: { color: "#f97316", glyph: "✦", label: "Coordinator" },
  bystander: { color: color.bystander, glyph: "○", label: "Potential bystander" },
  unknown: { color: color.unknown, glyph: "?", label: "Unknown" },
};

/**
 * An account with no role record. Not the supplied role "unknown": that one is
 * a classification the model made, this is the absence of one.
 */
export const noRoleStyle = { color: color.unknown, glyph: "—", label: "No role supplied" } as const;

/** Risk mode: bucketed display of a SUPPLIED score. Never recomputed in the UI. */
export function riskColor(score: number | undefined): string {
  if (score == null) return color.unknown;
  if (score >= 0.75) return color.risk;
  if (score >= 0.5) return color.review;
  return color.accent;
}

export const linkStyle: Record<NetworkLinkKind, { dashed: boolean; color: string; label: string }> = {
  observed_transfer: { dashed: false, color: color.accent, label: "Observed transfer" },
  shared_identifier: { dashed: false, color: color.review, label: "Shared identifier (verified)" },
  similarity: { dashed: true, color: color.inferred, label: "Inferred similarity (lead)" },
};
