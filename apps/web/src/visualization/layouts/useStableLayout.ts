/**
 * Gives every account in the graph a position and keeps it for as long as the
 * view is mounted, even if the account drops out (replay reset) and comes back.
 * One request runs at a time; whatever arrives meanwhile goes into the next one.
 */
import { useEffect, useRef, useState } from "react";
import type { GraphVM } from "@/visualization/graph/viewModel";
import type { ForceLayoutResponse, LayoutWorkerRequest } from "@/workers/layout.worker";
import { layoutNewNodes, type LayoutRequest } from "./stableLayout";

export type Positions = ReadonlyMap<string, readonly [number, number]>;

export function useStableLayout(graph: GraphVM): Positions {
  const [positions, setPositions] = useState<Positions>(new Map());
  const known = useRef<Positions>(positions);
  const latest = useRef(graph);
  const pump = useRef<() => void>(() => {});

  useEffect(() => {
    let pendingIds: string[] | null = null;
    let worker: Worker | null = null;

    const finish = (xy: Float32Array) => {
      const next = new Map(known.current);
      pendingIds?.forEach((id, i) => next.has(id) || next.set(id, [xy[i * 2]!, xy[i * 2 + 1]!]));
      pendingIds = null;
      known.current = next;
      setPositions(next);
      run();
    };
    const run = () => {
      const { nodes, edges } = latest.current;
      if (pendingIds || nodes.every((n) => known.current.has(n.id))) return;
      pendingIds = nodes.map((n) => n.id);
      const request = buildRequest(pendingIds, edges, known.current);
      const message: LayoutWorkerRequest = { kind: "force", request };
      if (worker) worker.postMessage(message, [request.positions.buffer, request.links.buffer]);
      else finish(layoutNewNodes(request));
    };

    if (typeof Worker !== "undefined") {
      worker = new Worker(new URL("../../workers/layout.worker.ts", import.meta.url), { type: "module" });
      worker.onmessage = (e: MessageEvent<ForceLayoutResponse>) => finish(e.data.positions);
      worker.onerror = () => {
        // Slower, but the graph still appears.
        worker?.terminate();
        worker = null;
        pendingIds = null;
        run();
      };
    }
    pump.current = run;
    run();
    return () => {
      worker?.terminate();
      pump.current = () => {};
    };
  }, []);

  useEffect(() => {
    latest.current = graph;
    pump.current();
  }, [graph]);

  return positions;
}

export function buildRequest(ids: string[], edges: GraphVM["edges"], known: Positions): LayoutRequest {
  const index = new Map(ids.map((id, i) => [id, i]));
  const positions = new Float32Array(ids.length * 2).fill(NaN);
  ids.forEach((id, i) => {
    const p = known.get(id);
    if (p) positions.set(p, i * 2);
  });
  const pairs = new Set<string>();
  const links: number[] = [];
  for (const e of edges) {
    const key = e.source < e.target ? `${e.source}\n${e.target}` : `${e.target}\n${e.source}`;
    if (pairs.has(key)) continue; // parallel transfers must not pull twice as hard
    pairs.add(key);
    links.push(index.get(e.source)!, index.get(e.target)!);
  }
  return { positions, links: Uint32Array.from(links) };
}
