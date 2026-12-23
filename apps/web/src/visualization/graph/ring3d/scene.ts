/**
 * The 3D candidate-ring view's scene, without React or a canvas, so it can be
 * tested. Positions are for the picture only. The rings themselves come from
 * ringGroups.ts (supplied ml/candidate-ring records); nothing here groups
 * accounts. Degree and "hub" are display counts, not judgments.
 */
import { themes } from "@/styles/tokens";
import { ringKey, type RingGroups } from "../ringGroups";
import type { GraphVM } from "../viewModel";

export type Vec3 = [number, number, number];
export type Rgb = [number, number, number];

/** The look reference's four ring colours (cluster-3d-reference.html), then the dark theme's. */
const REFERENCE: Rgb[] = [
  [40, 180, 255],
  [180, 90, 255],
  [255, 140, 50],
  [60, 220, 110],
];
export const GREY: Rgb = [150, 160, 175];
/** Accounts in more than one ring: neutral, never one ring's colour. */
export const MULTI: Rgb = [228, 233, 242];

/** A ring's colour. From the fifth ring on, colours can come round again, but the letter is always new. */
export function ringRgb(k: number): Rgb {
  if (k < REFERENCE.length) return REFERENCE[k]!;
  const v = parseInt(themes.dark.clusterColor(k).slice(1), 16);
  return [v >> 16, (v >> 8) & 255, v & 255];
}
export const css = (c: Rgb, a = 1) => `rgba(${c[0]}, ${c[1]}, ${c[2]}, ${a})`;

export interface SceneNode {
  id: string;
  /** Every ring the account is in at the cursor. */
  rings: number[];
  /** Target position. */
  p: Vec3;
  /** Mark size before projection. */
  size: number;
  degree: number;
  hub: boolean;
  /** Earliest loaded transfer touching the account. */
  firstSeen: string | null;
  color: Rgb;
}

export interface SceneLink {
  a: number;
  b: number;
  /** A ring number when both ends are in that one ring only; otherwise null. */
  ring: number | null;
  transfers: number;
}

export interface SceneBubble {
  ring: number;
  ringId: string;
  c: Vec3;
  r: number;
  size: number;
  color: Rgb;
}

export interface Scene {
  nodes: SceneNode[];
  links: SceneLink[];
  bubbles: SceneBubble[];
  index: Map<string, number>;
  /** Radius that holds everything, for fitting the view. */
  extent: number;
}

/** Fixed spots for up to four rings: those of the look reference. */
const SPOTS: Vec3[] = [
  [-125, -75, 40],
  [95, -95, -60],
  [-135, 85, -50],
  [105, 75, 60],
];

/** FNV-1a, then three numbers in [0, 1): a stable place for an account, whatever else is loaded. */
function hash3(s: string): Vec3 {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) h = Math.imul(h ^ s.charCodeAt(i), 16777619);
  const out: number[] = [];
  for (let i = 0; i < 3; i++) {
    h = Math.imul(h ^ (h >>> 15), 2246822507);
    h = Math.imul(h ^ (h >>> 13), 3266489909);
    h ^= h >>> 16;
    out.push((h >>> 0) / 4294967296);
  }
  return out as Vec3;
}

function direction(u: number, v: number): Vec3 {
  const z = u * 2 - 1;
  const a = v * Math.PI * 2;
  const q = Math.sqrt(1 - z * z);
  return [q * Math.cos(a), z, q * Math.sin(a)];
}

const add = (a: Vec3, b: Vec3, s = 1): Vec3 => [a[0] + b[0] * s, a[1] + b[1] * s, a[2] + b[2] * s];
const sub = (a: Vec3, b: Vec3): Vec3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
export const length = (a: Vec3) => Math.hypot(a[0], a[1], a[2]);

/** Where ring k sits, of `total` in the replay: the same place all replay long. */
function spot(k: number, total: number): Vec3 {
  if (total <= SPOTS.length) return SPOTS[k]!;
  const radius = 190 * Math.cbrt(total / 4);
  const y = 1 - ((k + 0.5) / total) * 2;
  const q = Math.sqrt(1 - y * y);
  const a = k * 2.399963;
  return [radius * q * Math.cos(a), radius * y, radius * q * Math.sin(a)];
}

export const bubbleRadius = (size: number) => 30 + 12 * Math.cbrt(Math.max(1, size));

export function buildScene(graph: Pick<GraphVM, "nodes" | "edges">, groups: RingGroups): Scene {
  const firstSeen = new Map<string, string>();
  for (const e of graph.edges)
    for (const a of [e.source, e.target]) {
      const t = firstSeen.get(a);
      if (!t || e.timestamp < t) firstSeen.set(a, e.timestamp);
    }

  // Bubbles: each reached ring at its spot, spread out together until none overlap.
  const present = groups.rings.map((g) => ({ ...g, c: spot(g.index, Math.max(groups.total, g.index + 1)), r: bubbleRadius(g.size) }));
  let spread = 1;
  for (let i = 0; i < present.length; i++)
    for (let j = i + 1; j < present.length; j++) {
      const a = present[i]!, b = present[j]!;
      const d = length(sub(a.c, b.c));
      if (d > 0) spread = Math.max(spread, (a.r + b.r + 24) / d);
    }
  const bubbles: SceneBubble[] = present.map((g) => ({
    ring: g.index,
    ringId: g.ringId,
    c: [g.c[0] * spread, g.c[1] * spread, g.c[2] * spread],
    r: g.r,
    size: g.size,
    color: ringRgb(g.index),
  }));
  const bubbleOf = new Map(bubbles.map((b) => [b.ring, b]));

  // The hub of a ring: its member (in that ring only) with the most links so far.
  const hubOf = new Map<number, GraphVM["nodes"][number]>();
  for (const n of graph.nodes) {
    const key = ringKey(groups.of.get(n.id));
    if (typeof key !== "number" || !bubbleOf.has(key)) continue;
    const best = hubOf.get(key);
    if (!best || n.degree > best.degree || (n.degree === best.degree && n.id < best.id)) hubOf.set(key, n);
  }

  const shell = Math.max(220, ...bubbles.map((b) => length(b.c) + b.r)) + 50;
  const nodes: SceneNode[] = graph.nodes.map((n) => {
    const rings = groups.of.get(n.id) ?? [];
    const key = ringKey(rings);
    const [u, v, w] = hash3(n.id);
    const seen = firstSeen.get(n.id) ?? null;
    if (typeof key === "number" && bubbleOf.has(key)) {
      const b = bubbleOf.get(key)!;
      const hub = hubOf.get(key)?.id === n.id;
      const p = hub ? b.c : add(b.c, direction(u, v), b.r * (0.28 + 0.64 * Math.cbrt(w)));
      return { id: n.id, rings, p, size: hub ? 7 : Math.min(4.4, 1.6 + 0.55 * Math.sqrt(n.degree)), degree: n.degree, hub, firstSeen: seen, color: b.color };
    }
    if (key === "multi") {
      // In the gap between its first two rings' bubbles: inside neither, and in no one ring's colour.
      const [a, b] = rings.map((k) => bubbleOf.get(k)!).filter(Boolean);
      if (a && b) {
        const d = sub(b.c, a.c);
        const dist = length(d) || 1;
        const t = (a.r + (dist - a.r - b.r) / 2) / dist;
        return { id: n.id, rings, p: add(add(a.c, d, t), direction(u, v), 6 * w), size: 3.2, degree: n.degree, hub: false, firstSeen: seen, color: MULTI };
      }
    }
    // In no ring: on a shell outside every bubble.
    return { id: n.id, rings, p: add([0, 0, 0], direction(u, v), shell + 30 * w), size: 2.6, degree: n.degree, hub: false, firstSeen: seen, color: GREY };
  });
  const index = new Map(nodes.map((n, i) => [n.id, i]));

  const byPair = new Map<string, SceneLink>();
  for (const e of graph.edges) {
    const a = index.get(e.source);
    const b = index.get(e.target);
    if (a === undefined || b === undefined || a === b) continue;
    const key = a < b ? `${a}|${b}` : `${b}|${a}`;
    const link = byPair.get(key);
    if (link) {
      link.transfers++;
      continue;
    }
    const ka = ringKey(nodes[a]!.rings);
    const kb = ringKey(nodes[b]!.rings);
    byPair.set(key, { a, b, ring: typeof ka === "number" && ka === kb ? ka : null, transfers: 1 });
  }

  const extent = Math.max(150, ...nodes.map((n) => length(n.p) + n.size * 3), ...bubbles.map((b) => length(b.c) + b.r));
  return { nodes, links: [...byPair.values()], bubbles, index, extent };
}

export interface Camera {
  /** Turn about the vertical axis, and tilt, in radians. */
  ry: number;
  rx: number;
  zoom: number;
  /** Point the view turns about. */
  centre: Vec3;
  /** Screen offset in CSS pixels. */
  pan: [number, number];
}

export const HOME: Camera = { ry: 0.35, rx: 0.22, zoom: 1, centre: [0, 0, 0], pan: [0, 0] };

/** Screen x, y, scale and depth (larger is nearer) of a point, as the look reference projects it. */
export function project(p: Vec3, cam: Camera, w: number, h: number, extent: number): [number, number, number, number] {
  const a = p[0] - cam.centre[0];
  const b = p[1] - cam.centre[1];
  const c = p[2] - cam.centre[2];
  const cy = Math.cos(cam.ry), sy = Math.sin(cam.ry), cx = Math.cos(cam.rx), sx = Math.sin(cam.rx);
  const x = a * cy + c * sy;
  const z = c * cy - a * sy;
  const y = b * cx - z * sx;
  const depth = z * cx + b * sx;
  const distance = extent * 2.07;
  const fit = Math.min(w / (extent * 1.9), h / (extent * 1.35));
  const k = (distance / Math.max(1, distance - depth)) * fit * cam.zoom;
  return [w / 2 + cam.pan[0] + x * k, h / 2 + cam.pan[1] + y * k, k, depth];
}

/** The account under a screen point: the closest within reach, the nearer one on a tie. */
export function pick(points: readonly (readonly [number, number, number, number])[], x: number, y: number, reach = 14, allowed?: (i: number) => boolean): number {
  let best = -1;
  let bestD = Infinity;
  let bestDepth = -Infinity;
  points.forEach((p, i) => {
    if (allowed && !allowed(i)) return;
    const d = Math.hypot(p[0] - x, p[1] - y);
    if (d > reach) return;
    if (d < bestD - 0.5 || (Math.abs(d - bestD) <= 0.5 && p[3] > bestDepth)) {
      best = i;
      bestD = d;
      bestDepth = p[3];
    }
  });
  return best;
}
