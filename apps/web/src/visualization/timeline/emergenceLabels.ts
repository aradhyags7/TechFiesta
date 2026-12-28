/**
 * Places the "Estimated" and "Detected" labels so they cover neither the lane
 * names, nor the edge of the chart, nor each other. The estimate reads leftwards
 * from its mark and the detection rightwards; each flips when it has no room, and
 * if they would then overlap the detection drops to a second row.
 */
export interface LabelSpot {
  x: number;
  anchor: "start" | "end";
  row: 0 | 1;
}

const OFFSET = 10;
const CHAR = 6.2; // about one 11px character
export const labelWidth = (text: string) => text.length * CHAR;

const span = (s: LabelSpot, w: number): [number, number] => (s.anchor === "end" ? [s.x - w, s.x] : [s.x, s.x + w]);

export function emergenceLabels(p: { estimatedX: number; detectedX: number; estimatedW: number; detectedW: number; left: number; right: number }): { estimated: LabelSpot; detected: LabelSpot } {
  const estimated: LabelSpot =
    p.estimatedX - OFFSET - p.estimatedW >= p.left ? { x: p.estimatedX - OFFSET, anchor: "end", row: 0 } : { x: p.estimatedX + OFFSET, anchor: "start", row: 0 };
  const detected: LabelSpot =
    p.detectedX + OFFSET + p.detectedW <= p.right ? { x: p.detectedX + OFFSET, anchor: "start", row: 0 } : { x: p.detectedX - OFFSET, anchor: "end", row: 0 };
  const [a0, a1] = span(estimated, p.estimatedW);
  const [b0, b1] = span(detected, p.detectedW);
  return a0 < b1 && b0 < a1 ? { estimated, detected: { ...detected, row: 1 } } : { estimated, detected };
}
