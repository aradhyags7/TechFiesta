/**
 * Left-to-right layout in time order. An account sits one column after the
 * account that first sent it money. An account that sent before it received sits
 * one column before whoever it paid, or in the first column if that account is
 * new too. A long column wraps into several side by side, and then a gap marks
 * the next step. Pure and deterministic.
 */
import type { GraphVM } from "@/visualization/graph/viewModel";
import type { Positions } from "./useStableLayout";

const COLUMN = 190;
const ROW = 96;
const MIN_ROWS = 8;

export function timeLayout({ nodes, edges }: GraphVM): Positions {
  const ordered = [...edges].sort((a, b) => Date.parse(a.timestamp) - Date.parse(b.timestamp) || (a.id < b.id ? -1 : 1));
  const column = new Map<string, number>();
  for (const e of ordered) {
    if (!column.has(e.source)) column.set(e.source, Math.max(0, (column.get(e.target) ?? 0) - 1));
    if (!column.has(e.target)) column.set(e.target, column.get(e.source)! + 1);
  }
  for (const n of nodes) if (!column.has(n.id)) column.set(n.id, 0); // no transfers shown

  // `column` lists accounts by first appearance, which is the starting order inside each column.
  const columns: string[][] = [];
  for (const [id, c] of column) (columns[c] ??= []).push(id);

  const neighbours = new Map<string, Set<string>>();
  for (const { source, target } of edges) {
    if (source === target) continue;
    neighbours.set(source, (neighbours.get(source) ?? new Set()).add(target));
    neighbours.set(target, (neighbours.get(target) ?? new Set()).add(source));
  }
  // Roughly as many rows as fill a wide panel. Small cases never wrap.
  const maxRows = Math.max(MIN_ROWS, Math.ceil(Math.sqrt(nodes.length)));
  const lanes = (ids: string[]) => Math.ceil(ids.length / maxRows);
  const y = new Map<string, number>();
  const place = (ids: string[]) => {
    const wide = lanes(ids);
    const rows = Math.ceil(ids.length / wide);
    ids.forEach((id, i) => y.set(id, (Math.floor(i / wide) - (rows - 1) / 2) * ROW));
  };
  columns.forEach(place);
  // Pull each account level with its neighbours a few times, which untangles most crossings.
  for (let pass = 0; pass < 6; pass++) {
    for (const ids of pass % 2 ? [...columns].reverse() : columns) {
      const mean = new Map(
        ids.map((id) => {
          const ys = [...(neighbours.get(id) ?? [])].map((n) => y.get(n)!);
          return [id, ys.length ? ys.reduce((a, b) => a + b, 0) / ys.length : y.get(id)!];
        }),
      );
      ids.sort((a, b) => mean.get(a)! - mean.get(b)!);
      place(ids);
    }
  }
  const wraps = columns.some((ids) => lanes(ids) > 1);
  const at = new Map<string, readonly [number, number]>();
  let left = 0;
  for (const ids of columns) {
    const wide = lanes(ids);
    ids.forEach((id, i) => at.set(id, [left + (i % wide) * COLUMN, y.get(id)!]));
    left += (wide + (wraps ? 1 : 0)) * COLUMN;
  }
  return at;
}
