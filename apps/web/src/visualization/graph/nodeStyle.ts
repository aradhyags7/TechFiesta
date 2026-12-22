/** How an account looks in every canvas renderer. */
import type { EncodingMode } from "@/stores/investigation";
import { noRoleStyle, riskColor, roleStyle } from "@/styles/tokens";
import type { GraphNodeVM } from "./viewModel";

export function nodeColor(n: GraphNodeVM, mode: EncodingMode): string {
  return mode === "role" ? (n.role ? roleStyle[n.role].color : noRoleStyle.color) : riskColor(n.riskScore);
}

/** Text next to the mark, so color is never the only channel. */
export function nodeLabel(n: GraphNodeVM, mode: EncodingMode): string {
  if (mode === "risk" && n.riskScore != null) return `${n.id} · ${n.riskScore.toFixed(2)}`;
  if (mode === "role") return `${n.role ? roleStyle[n.role].glyph : noRoleStyle.glyph} ${n.id}`;
  return n.id;
}
