/**
 * Display-only facts about a drawn AFCE flow, read from its observed transfers
 * alone: where each account sits in the flow, and what share of a box's observed
 * inflow each transfer is. Nothing here reads or estimates an attributed amount.
 */
import type { TimeExpandedFlow } from "./timeExpanded";

export type FlowPosition = "sends" | "both" | "receives";

/** Fixed order: each position's colour slot in the series palette, and the key's order. */
export const FLOW_POSITIONS: readonly { key: FlowPosition; label: string; slot: number }[] = [
  { key: "sends", label: "Sends only", slot: 0 },
  { key: "both", label: "Receives and sends", slot: 1 },
  { key: "receives", label: "Receives only", slot: 2 },
];

/** Per account, so that every box of one account has the same colour. */
export function accountPositions(flow: TimeExpandedFlow): Map<string, FlowPosition> {
  const sends = new Set(flow.bands.map((b) => b.from));
  const receives = new Set(flow.bands.map((b) => b.to));
  const out = new Map<string, FlowPosition>();
  for (const box of flow.boxes) {
    const s = sends.has(box.account);
    const r = receives.has(box.account);
    out.set(box.account, s && r ? "both" : s ? "sends" : r ? "receives" : "both");
  }
  return out;
}

/**
 * One colour per account, in the order the accounts first appear in the flow
 * (stable for a run). Past the palette's last slot, accounts share `other`.
 */
export function accountColors(flow: TimeExpandedFlow, palette: readonly string[], other: string): Map<string, string> {
  const out = new Map<string, string>();
  for (const box of flow.boxes) if (!out.has(box.account)) out.set(box.account, palette[out.size] ?? other);
  return out;
}

export function positionColor(position: FlowPosition, palette: readonly string[]): string {
  return palette[FLOW_POSITIONS.find((p) => p.key === position)!.slot]!;
}

export function positionLabel(position: FlowPosition): string {
  return FLOW_POSITIONS.find((p) => p.key === position)!.label;
}

/**
 * Each transfer's share of the observed amount its target box received, only for
 * boxes that received more than one transfer (one alone is always 100%).
 */
export function inflowShares(flow: TimeExpandedFlow): Map<string, number> {
  const into = new Map<string, { total: number; count: number }>();
  for (const b of flow.bands) {
    const t = into.get(b.target) ?? { total: 0, count: 0 };
    t.total += b.observedMinor;
    t.count += 1;
    into.set(b.target, t);
  }
  const out = new Map<string, number>();
  for (const b of flow.bands) {
    const t = into.get(b.target)!;
    if (t.count > 1 && t.total > 0) out.set(b.id, b.observedMinor / t.total);
  }
  return out;
}

export function formatShare(share: number): string {
  return share < 0.01 ? "<1%" : `${Math.round(share * 100)}%`;
}
