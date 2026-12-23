/**
 * Candidate-ring grouping for the "Rings" colouring (2D) and the 3D ring view.
 *
 * SUPPLIED, never worked out here: the groups are the account_ids of the
 * ml/candidate-ring records of one snapshot, the newest one at or before the
 * replay cursor (with no replay running, the newest one). A candidate ring comes
 * from a suspicion model, so every label says "suspected". The colour tells the
 * rings apart and nothing else: it is not a risk level and not a finding.
 *
 * A ring keeps its number (and so its letter and colour) for the whole replay:
 * numbers follow ring_id order over every ring record, not only those reached.
 * An account in two rings keeps both; it is never put in one of them silently.
 */
import { useMemo } from "react";
import { packSiblings } from "d3";
import type { CandidateRing, Snapshot } from "@/api/generated/contracts";
import { useCandidateRings, useSnapshots } from "@/api/queries";
import { useReplayCursor } from "@/hooks/useVisibleTransactions";
import { isReplaying, usePlayback, type PlaybackState } from "@/stores/playback";
import type { GraphVM } from "./viewModel";

export interface RingGroup {
  ringId: string;
  /** Fixed for the whole replay: gives the letter and the colour. */
  index: number;
  /** Accounts in the ring record. */
  size: number;
}

export interface RingGroups {
  /** The snapshot the rings were read from; null before the first one is reached. */
  snapshotId: string | null;
  /** Rings in that snapshot, by index. */
  rings: RingGroup[];
  /** Account → index of every ring it is in at that snapshot, ascending. */
  of: Map<string, number[]>;
  /** Rings in the whole replay, reached or not, so a view can keep a place for each. */
  total: number;
}

export const NONE: RingGroups = { snapshotId: null, rings: [], of: new Map(), total: 0 };

export const NO_RING_LABEL = "Not in any candidate ring";
export const MULTI_RING_LABEL = "In more than one candidate ring";

const byId = (a: string, b: string) => a.localeCompare(b, "en", { numeric: true });

/**
 * The rings at the replay cursor. Only snapshots with at least one ring record
 * count; a snapshot whose time is unknown is never guessed at.
 */
export function ringGroupsAt(rings: CandidateRing[], snapshots: Snapshot[], playback: Pick<PlaybackState, "status" | "asOf">): RingGroups {
  const index = new Map([...new Set(rings.map((r) => r.ring_id))].sort(byId).map((id, i) => [id, i]));
  const times = new Map(snapshots.map((s) => [s.snapshot_id, s.as_of]));
  const none: RingGroups = { ...NONE, of: new Map(), total: index.size };
  const replaying = isReplaying(playback);
  if (replaying && !playback.asOf) return none;
  const limit = replaying ? Date.parse(playback.asOf!) : Infinity;
  let best: { id: string; at: number } | null = null;
  for (const id of new Set(rings.map((r) => r.snapshot_id))) {
    const iso = times.get(id);
    const at = iso ? Date.parse(iso) : NaN;
    if (Number.isNaN(at) || at > limit) continue;
    if (!best || at > best.at || (at === best.at && byId(id, best.id) > 0)) best = { id, at };
  }
  if (!best) return none;
  const reached = rings.filter((r) => r.snapshot_id === best.id).sort((a, b) => byId(a.ring_id, b.ring_id));
  const of = new Map<string, number[]>();
  const groups: RingGroup[] = [];
  for (const r of reached) {
    const k = index.get(r.ring_id)!;
    if (groups.some((g) => g.index === k)) continue; // one record per ring and snapshot
    const members = [...new Set(r.account_ids)];
    groups.push({ ringId: r.ring_id, index: k, size: members.length });
    for (const id of members) {
      const list = of.get(id);
      if (list) list.push(k);
      else of.set(id, [k]);
    }
  }
  for (const list of of.values()) list.sort((a, b) => a - b);
  return { snapshotId: best.id, rings: groups, of, total: index.size };
}

/** The supplied rings at the replay cursor, read only while a view needs them. */
export function useRingGroups(on: boolean): RingGroups | null {
  const rings = useCandidateRings().data;
  const snapshots = useSnapshots().data;
  const status = usePlayback((s) => s.status);
  const asOf = useReplayCursor();
  return useMemo(() => (on ? ringGroupsAt(rings ?? [], snapshots ?? [], { status, asOf }) : null), [on, rings, snapshots, status, asOf]);
}

/** Letter of a ring number: 0 → A, 25 → Z, 26 → AA. Never repeats, so a reused colour always has another letter. */
export function ringLetter(k: number): string {
  let s = "";
  for (let n = k + 1; n > 0; n = Math.floor((n - 1) / 26)) s = String.fromCharCode(65 + ((n - 1) % 26)) + s;
  return s;
}

export const ringLabel = (k: number) => `Candidate ring ${ringLetter(k)} (suspected)`;

/** One ring: its number. Several: "multi". None: undefined. */
export type RingKey = number | "multi" | undefined;
export function ringKey(rings: readonly number[] | undefined): RingKey {
  return !rings || rings.length === 0 ? undefined : rings.length > 1 ? "multi" : rings[0];
}

/** Hover text: every ring the account is in, or that it is in none. */
export function ringsText(rings: readonly number[] | undefined, groups: RingGroups | null): string {
  if (!rings || rings.length === 0) return NO_RING_LABEL;
  return rings.map((k) => `${ringLabel(k)} · ${groups?.rings.find((g) => g.index === k)?.ringId ?? ""}`).join("; ");
}

export interface RingDisc {
  ring: number;
  /** Centre and halo radius, in layout space. */
  x: number;
  y: number;
  r: number;
  /** The ring's best-connected account so far, drawn at the centre. */
  hub: string;
}

export interface RingLayout {
  positions: Map<string, readonly [number, number]>;
  discs: RingDisc[];
}

const CENTRE = 2048;
const GOLDEN = 2.399963;
/** Layout groups that get no halo. */
const MULTI = -2;
const OUTSIDE = -1;

/**
 * The 2D ring colouring's drawing positions: each ring a disc with its
 * best-connected account at the centre and the rest spiralling out by number of
 * connections, discs packed apart. Accounts in several rings, then accounts in
 * none, are separate groups without a halo. For the picture only; deterministic.
 */
export function ringLayout(groups: RingGroups, nodes: readonly Pick<GraphVM["nodes"][number], "id" | "degree">[]): RingLayout {
  const buckets = new Map<number, Pick<GraphVM["nodes"][number], "id" | "degree">[]>();
  for (const n of nodes) {
    const key = ringKey(groups.of.get(n.id));
    const c = key === undefined ? OUTSIDE : key === "multi" ? MULTI : key;
    const b = buckets.get(c);
    if (b) b.push(n);
    else buckets.set(c, [n]);
  }
  const step = Math.min(40, 1800 / Math.sqrt(2 * Math.max(1, nodes.length)));
  const rank = (c: number) => (c >= 0 ? c : c === MULTI ? 1e9 : 2e9);
  const circles = [...buckets.keys()]
    .sort((a, b) => rank(a) - rank(b))
    .map((c) => {
      const members = buckets.get(c)!.sort((a, b) => b.degree - a.degree || (a.id < b.id ? -1 : 1));
      const halo = step * Math.sqrt(members.length + 2) + step * 1.6;
      return { c, members, halo, r: halo + step, x: 0, y: 0 };
    });
  packSiblings(circles);
  const positions = new Map<string, readonly [number, number]>();
  const discs: RingDisc[] = [];
  for (const { c, members, halo, x, y } of circles) {
    members.forEach((m, i) => {
      const d = i === 0 ? 0 : step * Math.sqrt(i + 2);
      positions.set(m.id, [CENTRE + x + d * Math.cos(i * GOLDEN), CENTRE + y + d * Math.sin(i * GOLDEN)]);
    });
    if (c >= 0) discs.push({ ring: c, x: CENTRE + x, y: CENTRE + y, r: halo, hub: members[0]!.id });
  }
  return { positions, discs };
}
