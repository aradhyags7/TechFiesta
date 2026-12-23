/** How an account looks in every canvas renderer. */
import type { EncodingMode } from "@/stores/investigation";
import { noRoleStyle, roleStyle, type ThemeTokens } from "@/styles/tokens";
import { clusterName } from "./clusters";
import type { GraphNodeVM } from "./viewModel";

/** `cluster` is the account's cluster number in cluster mode (see clusters.ts). */
export function nodeColor(n: GraphNodeVM, mode: EncodingMode, t: ThemeTokens, cluster?: number): string {
  if (mode === "cluster") return t.clusterColor(cluster);
  return mode === "role" ? (n.role ? t.roleColor[n.role] : t.noRoleColor) : t.riskColor(n.riskScore);
}

/** Text next to the mark, so color is never the only channel. */
export function nodeLabel(n: GraphNodeVM, mode: EncodingMode, cluster?: number): string {
  if (mode === "cluster") return cluster === undefined ? n.id : `${n.id} · ${clusterName(cluster)}`;
  if (mode === "risk" && n.riskScore != null) return `${n.id} · ${n.riskScore.toFixed(2)}`;
  if (mode === "role") return `${n.role ? roleStyle[n.role].glyph : noRoleStyle.glyph} ${n.id}`;
  return n.id;
}
