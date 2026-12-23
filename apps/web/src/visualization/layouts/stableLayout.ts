/**
 * Force layout that never moves an account once it has a position. Known nodes
 * are pinned and only new ones settle around them. Pure and deterministic, so it
 * runs the same in the worker, in tests and as the no-worker fallback.
 */
import { forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY, type SimulationNodeDatum } from "d3";

/** cosmos.gl centres its view on (2048, 2048). */
export const LAYOUT_CENTER = 2048;

export interface LayoutRequest {
  /** [x0, y0, x1, y1, …]. NaN marks a node that still needs a position. */
  positions: Float32Array;
  /** [source0, target0, source1, target1, …] as node indices. */
  links: Uint32Array;
}

export function layoutNewNodes({ positions, links }: LayoutRequest): Float32Array {
  const count = positions.length / 2;
  const neighbours = new Map<number, number>();
  for (let i = 0; i < links.length; i += 2) {
    const a = links[i]!;
    const b = links[i + 1]!;
    if (!Number.isNaN(positions[b * 2]!)) neighbours.set(a, b);
    if (!Number.isNaN(positions[a * 2]!)) neighbours.set(b, a);
  }

  let pinned = 0;
  const nodes: SimulationNodeDatum[] = Array.from({ length: count }, (_, i) => {
    const x = positions[i * 2]!;
    const y = positions[i * 2 + 1]!;
    if (!Number.isNaN(x)) {
      pinned++;
      return { x, y, fx: x, fy: y };
    }
    // Start beside a placed neighbour if there is one, otherwise on a spiral around the centre.
    const angle = i * 2.399963; // golden angle: spreads points evenly
    const near = neighbours.get(i);
    const radius = near === undefined ? 22 * Math.sqrt(i + 1) : 45;
    const [ox, oy] =
      near === undefined ? [LAYOUT_CENTER, LAYOUT_CENTER] : [positions[near * 2]!, positions[near * 2 + 1]!];
    return { x: ox + radius * Math.cos(angle), y: oy + radius * Math.sin(angle) };
  });
  if (pinned === count) return positions.slice();

  const linkData = [];
  for (let i = 0; i < links.length; i += 2) {
    if (links[i] !== links[i + 1]) linkData.push({ source: links[i]!, target: links[i + 1]! });
  }
  const sim = forceSimulation(nodes)
    .force("link", forceLink(linkData).distance(55))
    .force("charge", forceManyBody().strength(-120).theta(1.1).distanceMax(900))
    .force("collide", forceCollide(14))
    .force("x", forceX(LAYOUT_CENTER).strength(0.05))
    .force("y", forceY(LAYOUT_CENTER).strength(0.05))
    .stop();
  // Fewer ticks when most nodes are pinned, or when the graph is large.
  const ticks = pinned > 0 ? 60 : count > 1500 ? 120 : 300;
  sim.alphaDecay(1 - Math.pow(0.001, 1 / ticks));
  for (let i = 0; i < ticks; i++) sim.tick();

  const out = new Float32Array(count * 2);
  nodes.forEach((n, i) => {
    out[i * 2] = n.x!;
    out[i * 2 + 1] = n.y!;
  });
  return out;
}
