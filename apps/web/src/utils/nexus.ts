/**
 * The ring meta-graph for Nexus, from supplied records only. A ring appears once
 * it has an ml/candidate-ring record the replay has reached. intelligence/network-link
 * carries no time, so a link appears once both its rings have appeared. Nothing
 * here groups rings into operations or weighs a link.
 */
import type { CandidateRing, NetworkLink, NetworkLinkKind, Snapshot } from "@/api/generated/contracts";
import type { PlaybackState } from "@/stores/playback";
import { ringAsOf } from "@/utils/rings";

export interface MetaRing {
  id: string;
  /** The record reached at the cursor. */
  record: CandidateRing;
  /** Deterministic position: rings on a circle in ID order, no simulation. */
  x: number;
  y: number;
}

export interface MetaGraph {
  rings: MetaRing[];
  links: NetworkLink[];
  /** Supplied links with a ring that has not appeared yet. */
  hiddenLinks: number;
}

export const LINK_KINDS: NetworkLinkKind[] = ["observed_transfer", "shared_identifier", "similarity"];

/** cosmos.gl LinkStyle values: 0 solid, 1 dashed. */
export const linkDash = (kind: NetworkLinkKind) => (kind === "similarity" ? 1 : 0);

export const linkKey = (l: NetworkLink) => `${l.source_ring_id}>${l.target_ring_id}:${l.kind}`;

export function metaGraph(rings: CandidateRing[], snapshots: Snapshot[], links: NetworkLink[], playback: Pick<PlaybackState, "status" | "asOf">, radius = 100): MetaGraph {
  const ids = [...new Set(rings.map((r) => r.ring_id))].sort();
  const reached = ids.flatMap((id) => {
    const record = ringAsOf([id], rings, snapshots, playback);
    return record ? [{ id, record }] : [];
  });
  const n = reached.length;
  const placed = reached.map((r, i) => {
    const a = -Math.PI / 2 + (2 * Math.PI * i) / Math.max(1, n);
    return { ...r, x: n === 1 ? 0 : radius * Math.cos(a), y: n === 1 ? 0 : radius * Math.sin(a) };
  });
  const shown = new Set(placed.map((r) => r.id));
  const visible = links.filter((l) => shown.has(l.source_ring_id) && shown.has(l.target_ring_id));
  return { rings: placed, links: visible, hiddenLinks: links.length - visible.length };
}
