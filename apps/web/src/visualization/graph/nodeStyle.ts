/** How an account looks in every canvas renderer. */
import type { EncodingMode } from "@/stores/investigation";
import { noRoleStyle, roleStyle, type ThemeTokens } from "@/styles/tokens";
import { ringKey, ringLetter } from "./ringGroups";
import { ringHex } from "./ringPalette";
import type { GraphNodeVM } from "./viewModel";

/** Ring colouring: one colour per supplied ring (the same as in 3D), a neutral one for several rings, grey for none. */
export function ringColor(t: ThemeTokens, rings?: readonly number[]): string {
  const key = ringKey(rings);
  return key === undefined ? t.color.unknown : key === "multi" ? t.color.fg : ringHex(key);
}

/** `rings` is every candidate ring the account is in at the cursor (see ringGroups.ts). */
export function nodeColor(n: GraphNodeVM, mode: EncodingMode, t: ThemeTokens, rings?: readonly number[]): string {
  if (mode === "cluster") return ringColor(t, rings);
  return mode === "role" ? (n.role ? t.roleColor[n.role] : t.noRoleColor) : t.riskColor(n.riskScore);
}

/** Text next to the mark, so color is never the only channel. */
export function nodeLabel(n: GraphNodeVM, mode: EncodingMode, rings?: readonly number[]): string {
  if (mode === "cluster") return rings && rings.length > 0 ? `${n.id} · ${rings.map(ringLetter).join("+")}` : n.id;
  if (mode === "risk" && n.riskScore != null) return `${n.id} · ${n.riskScore.toFixed(2)}`;
  if (mode === "role") return `${n.role ? roleStyle[n.role].glyph : noRoleStyle.glyph} ${n.id}`;
  return n.id;
}
