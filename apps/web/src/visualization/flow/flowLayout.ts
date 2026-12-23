/**
 * Places a time-expanded AFCE flow: ELK's layered layout puts the boxes in
 * columns that follow the direction of the money, and d3-sankey stacks the bands
 * where they meet a box. Runs in the layout worker, or on the main thread if
 * workers are unavailable. Deterministic: the same flow always gets the same
 * geometry, keyed by the same IDs.
 *
 * Band width is the observed amount. Attributed amounts are drawn on the same
 * scale (`scale`), but never take part in the layout. A box is as tall as the
 * wider of its two band stacks: that is geometry only, never shown as an amount.
 */
import ELK, { type ElkNode } from "elkjs/lib/elk.bundled.js";
import { sankey } from "d3-sankey";
import type { TimeExpandedFlow } from "./timeExpanded";

export const BOX_WIDTH = 20;
/** The largest observed transfer is this many pixels wide. */
const BAND_MAX = 36;
/** So that small transfers stay visible and clickable. */
const BAND_MIN = 2;
/** Every account is a bar you can see and point at, however small its transfers. */
const BOX_MIN = 34;

export interface Rect { id: string; x0: number; y0: number; x1: number; y1: number }
export interface BandGeometry extends Rect { width: number }

export interface FlowGeometry {
  width: number;
  height: number;
  /** Pixels per minor unit, for observed and attributed amounts alike. */
  scale: number;
  boxes: Rect[];
  /** x0/y0 where a band leaves its source box, x1/y1 where it reaches its target, y at the band's centre. */
  bands: BandGeometry[];
  continuations: Rect[];
}

const OPTIONS = {
  "elk.algorithm": "layered",
  "elk.direction": "RIGHT",
  "elk.layered.spacing.nodeNodeBetweenLayers": "170",
  "elk.spacing.nodeNode": "60",
  "elk.spacing.componentComponent": "40",
  "elk.layered.considerModelOrder.strategy": "NODES_AND_EDGES",
  "elk.layered.nodePlacement.strategy": "NETWORK_SIMPLEX",
  "elk.padding": "[top=36,left=64,bottom=24,right=64]",
};

let elk: InstanceType<typeof ELK> | null = null;

export async function layoutFlow(flow: TimeExpandedFlow): Promise<FlowGeometry> {
  if (flow.boxes.length === 0) return { width: 0, height: 0, scale: 0, boxes: [], bands: [], continuations: [] };
  const largest = flow.bands.reduce((max, b) => Math.max(max, b.observedMinor), 1);
  const scale = BAND_MAX / largest;
  const bandWidth = new Map(flow.bands.map((b) => [b.id, Math.max(BAND_MIN, b.observedMinor * scale)]));
  const stackIn = new Map<string, number>();
  const stackOut = new Map<string, number>();
  for (const b of flow.bands) {
    stackOut.set(b.source, (stackOut.get(b.source) ?? 0) + bandWidth.get(b.id)!);
    stackIn.set(b.target, (stackIn.get(b.target) ?? 0) + bandWidth.get(b.id)!);
  }

  elk ??= new ELK();
  const graphIn: ElkNode = {
    id: "flow",
    layoutOptions: OPTIONS,
    children: flow.boxes.map((b) => ({
      id: b.id,
      width: BOX_WIDTH,
      height: Math.max(BOX_MIN, stackIn.get(b.id) ?? 0, stackOut.get(b.id) ?? 0),
    })),
    edges: [
      ...flow.bands.map((b) => ({ id: `band:${b.id}`, sources: [b.source], targets: [b.target] })),
      ...flow.continuations.map((c) => ({ id: `next:${c.id}`, sources: [c.source], targets: [c.target] })),
    ],
  };
  const laid = await elk.layout(graphIn);
  const placed = new Map((laid.children ?? []).map((c) => [c.id, c]));

  // d3-sankey links the bands to their boxes; the positions are ELK's.
  type Box = { id: string };
  type Band = { id: string };
  const layout = sankey<Box, Band>().nodeId((d) => d.id).iterations(0);
  const graph = layout({
    nodes: flow.boxes.map((b) => ({ id: b.id })),
    links: flow.bands.map((b) => ({ id: b.id, source: b.source, target: b.target, value: b.observedMinor })),
  });
  for (const n of graph.nodes) {
    const c = placed.get(n.id)!;
    n.x0 = c.x!;
    n.x1 = c.x! + c.width!;
    n.y0 = c.y!;
    n.y1 = c.y! + c.height!;
  }
  for (const l of graph.links) l.width = bandWidth.get(l.id)!;
  // Stack each box's bands in the order of the boxes at their other end, so they do not cross at the box.
  const y = (end: unknown) => (end as { y0: number }).y0;
  for (const n of graph.nodes) {
    n.sourceLinks!.sort((a, b) => y(a.target) - y(b.target) || (a.id < b.id ? -1 : 1));
    n.targetLinks!.sort((a, b) => y(a.source) - y(b.source) || (a.id < b.id ? -1 : 1));
  }
  layout.update(graph);
  // Centre each stack on its box.
  for (const n of graph.nodes) {
    const height = n.y1! - n.y0!;
    const outPad = (height - (stackOut.get(n.id) ?? 0)) / 2;
    const inPad = (height - (stackIn.get(n.id) ?? 0)) / 2;
    n.sourceLinks!.forEach((l) => (l.y0! += outPad));
    n.targetLinks!.forEach((l) => (l.y1! += inPad));
  }

  const box = (id: string) => placed.get(id)!;
  const middle = (id: string) => box(id).y! + box(id).height! / 2;
  return {
    width: laid.width ?? 0,
    height: laid.height ?? 0,
    scale,
    boxes: flow.boxes.map((b) => {
      const c = box(b.id);
      return { id: b.id, x0: c.x!, y0: c.y!, x1: c.x! + c.width!, y1: c.y! + c.height! };
    }),
    bands: graph.links.map((l) => {
      const source = l.source as unknown as Box;
      const target = l.target as unknown as Box;
      return { id: l.id, x0: box(source.id).x! + BOX_WIDTH, y0: l.y0!, x1: box(target.id).x!, y1: l.y1!, width: l.width! };
    }),
    continuations: flow.continuations.map((c) => ({
      id: c.id,
      x0: box(c.source).x! + BOX_WIDTH,
      y0: middle(c.source),
      x1: box(c.target).x!,
      y1: middle(c.target),
    })),
  };
}
