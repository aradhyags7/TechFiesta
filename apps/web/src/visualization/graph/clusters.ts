/**
 * Clusters of the loaded transaction graph, for colour and labels only: groups of
 * accounts more densely connected to each other than to the rest (Louvain
 * modularity on the number of transfers between two accounts, direction ignored).
 *
 * Found in this browser from what is loaded, so they can change as more loads.
 * A cluster is not a ring (rings are supplied, ml/candidate-ring) and not a
 * score, and nothing but the drawing uses it. Deterministic: the same graph
 * always gives the same clusters, numbered by size (0 is the largest).
 */
import { useMemo } from "react";
import { packSiblings } from "d3";
import type { GraphVM } from "./viewModel";

/** Smaller groups are not numbered and are drawn in the neutral colour. */
export const MIN_CLUSTER = 3;
const MAX_PASSES = 20;
const MAX_LEVELS = 10;

export interface Clusters {
  /** Account → cluster number, for accounts in a cluster of MIN_CLUSTER or more. */
  of: Map<string, number>;
  /** Accounts per cluster, by cluster number. */
  sizes: number[];
}

type Adjacency = Map<number, number>[];

/** One Louvain level: moves nodes between communities while modularity rises. */
function localMoves(adj: Adjacency): Int32Array {
  const n = adj.length;
  const community = Int32Array.from({ length: n }, (_, i) => i);
  const degree = new Float64Array(n);
  let total = 0;
  adj.forEach((row, i) => row.forEach((w) => ((degree[i]! += w), (total += w))));
  if (total === 0) return community;
  const tot = Float64Array.from(degree);
  const toCommunity = new Map<number, number>();
  for (let pass = 0; pass < MAX_PASSES; pass++) {
    let moved = false;
    for (let i = 0; i < n; i++) {
      const own = community[i]!;
      toCommunity.clear();
      for (const [j, w] of adj[i]!) if (j !== i) toCommunity.set(community[j]!, (toCommunity.get(community[j]!) ?? 0) + w);
      tot[own]! -= degree[i]!;
      let best = own;
      let bestGain = (toCommunity.get(own) ?? 0) - (tot[own]! * degree[i]!) / total;
      for (const [c, w] of toCommunity) {
        const gain = w - (tot[c]! * degree[i]!) / total;
        if (gain > bestGain + 1e-12 || (Math.abs(gain - bestGain) <= 1e-12 && c < best && best !== own)) {
          best = c;
          bestGain = gain;
        }
      }
      tot[best]! += degree[i]!;
      if (best !== own) {
        community[i] = best;
        moved = true;
      }
    }
    if (!moved) break;
  }
  return community;
}

export function findClusters(graph: Pick<GraphVM, "nodes" | "edges">): Clusters {
  const ids = graph.nodes.map((n) => n.id).sort();
  const index = new Map(ids.map((id, i) => [id, i]));
  let adj: Adjacency = ids.map(() => new Map());
  for (const e of graph.edges) {
    const a = index.get(e.source);
    const b = index.get(e.target);
    if (a === undefined || b === undefined || a === b) continue;
    adj[a]!.set(b, (adj[a]!.get(b) ?? 0) + 1);
    adj[b]!.set(a, (adj[b]!.get(a) ?? 0) + 1);
  }
  // member[i] = the community node i of the original graph belongs to, level by level.
  let member = Int32Array.from({ length: ids.length }, (_, i) => i);
  for (let level = 0; level < MAX_LEVELS; level++) {
    const community = localMoves(adj);
    const renumber = new Map<number, number>();
    for (const c of community) if (!renumber.has(c)) renumber.set(c, renumber.size);
    if (renumber.size === adj.length) break;
    member = member.map((m) => renumber.get(community[m]!)!);
    const next: Adjacency = Array.from({ length: renumber.size }, () => new Map());
    adj.forEach((row, i) => {
      const ci = renumber.get(community[i]!)!;
      for (const [j, w] of row) {
        const cj = renumber.get(community[j]!)!;
        next[ci]!.set(cj, (next[ci]!.get(cj) ?? 0) + w);
      }
    });
    adj = next;
  }
  // Number by size, largest first; ties by the first account (IDs are sorted).
  const groups = new Map<number, number[]>();
  member.forEach((c, i) => {
    const g = groups.get(c);
    if (g) g.push(i);
    else groups.set(c, [i]);
  });
  const ranked = [...groups.values()].filter((g) => g.length >= MIN_CLUSTER).sort((a, b) => b.length - a.length || a[0]! - b[0]!);
  const of = new Map<string, number>();
  ranked.forEach((g, k) => g.forEach((i) => of.set(ids[i]!, k)));
  return { of, sizes: ranked.map((g) => g.length) };
}

/** The graph's clusters, worked out only while the cluster colouring is on. */
export function useClusters(graph: Pick<GraphVM, "nodes" | "edges">, on: boolean): Clusters | null {
  return useMemo(() => (on ? findClusters(graph) : null), [graph, on]);
}

/** Letter name of a cluster number: 0 → A, 25 → Z, 26 → AA. */
export function clusterName(k: number): string {
  let s = "";
  for (let n = k + 1; n > 0; n = Math.floor((n - 1) / 26)) s = String.fromCharCode(65 + ((n - 1) % 26)) + s;
  return s;
}

export interface ClusterDisc {
  cluster: number;
  /** Centre and halo radius, in layout space. */
  x: number;
  y: number;
  r: number;
  /** The cluster's best-connected account, drawn at the centre. */
  hub: string;
}

export interface ClusterLayout {
  positions: Map<string, readonly [number, number]>;
  discs: ClusterDisc[];
}

const CENTRE = 2048;
const GOLDEN = 2.399963;

/**
 * Cluster mode's own drawing positions: each cluster a disc with its best-connected
 * account at the centre and the rest spiralling out by number of connections, discs
 * packed apart with the largest near the middle, accounts in no cluster last.
 * For the picture only; deterministic for the same graph.
 */
export function clusterLayout(clusters: Clusters, nodes: readonly Pick<GraphVM["nodes"][number], "id" | "degree">[]): ClusterLayout {
  const groups = new Map<number, Pick<GraphVM["nodes"][number], "id" | "degree">[]>();
  for (const n of nodes) {
    const c = clusters.of.get(n.id) ?? -1;
    const g = groups.get(c);
    if (g) g.push(n);
    else groups.set(c, [n]);
  }
  const step = Math.min(40, 1800 / Math.sqrt(2 * Math.max(1, nodes.length)));
  const circles = [...groups.keys()]
    .sort((a, b) => Number(a < 0) - Number(b < 0) || a - b)
    .map((c) => {
      const members = groups.get(c)!.sort((a, b) => b.degree - a.degree || (a.id < b.id ? -1 : 1));
      const halo = step * Math.sqrt(members.length + 2) + step * 1.6;
      return { c, members, halo, r: halo + step, x: 0, y: 0 };
    });
  packSiblings(circles);
  const positions = new Map<string, readonly [number, number]>();
  const discs: ClusterDisc[] = [];
  for (const { c, members, halo, x, y } of circles) {
    members.forEach((m, i) => {
      const d = i === 0 ? 0 : step * Math.sqrt(i + 2);
      positions.set(m.id, [CENTRE + x + d * Math.cos(i * GOLDEN), CENTRE + y + d * Math.sin(i * GOLDEN)]);
    });
    if (c >= 0) discs.push({ cluster: c, x: CENTRE + x, y: CENTRE + y, r: halo, hub: members[0]!.id });
  }
  return { positions, discs };
}
