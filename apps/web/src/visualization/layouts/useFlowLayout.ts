/**
 * Lays out an AFCE flow in the layout worker. Every new flow is a new request
 * with a higher version, and only the answer for the newest one is used, so a
 * slow answer for an older flow can never replace a newer one. Without workers
 * the same function runs on the main thread, under the same rule.
 */
import { useEffect, useRef, useState } from "react";
import type { FlowGeometry } from "@/visualization/flow/flowLayout";
import type { FlowLayoutResponse } from "@/visualization/flow/protocol";
import type { TimeExpandedFlow } from "@/visualization/flow/timeExpanded";
import type { LayoutWorkerRequest } from "@/workers/layout.worker";

interface Answer {
  flow: TimeExpandedFlow | null;
  geometry: FlowGeometry | null;
  error: string | null;
}

export interface FlowLayoutState {
  /** The newest answer. During `pending` it belongs to an earlier flow, so IDs may have changed. */
  geometry: FlowGeometry | null;
  /** True while the shown geometry is not for the current flow. */
  pending: boolean;
  error: string | null;
}

export function useFlowLayout(flow: TimeExpandedFlow | null): FlowLayoutState {
  const [answer, setAnswer] = useState<Answer>({ flow: null, geometry: null, error: null });
  const worker = useRef<Worker | null>(null);
  const version = useRef(0);
  const requested = useRef<TimeExpandedFlow | null>(null);
  const send = useRef<(flow: TimeExpandedFlow) => void>(() => {});

  useEffect(() => {
    const onMainThread = (target: TimeExpandedFlow, v: number) =>
      void import("@/visualization/flow/flowLayout")
        .then(({ layoutFlow }) => layoutFlow(target))
        .then(
          (geometry) => v === version.current && setAnswer({ flow: target, geometry, error: null }),
          (e: unknown) => v === version.current && setAnswer({ flow: target, geometry: null, error: String(e) }),
        );

    send.current = (target) => {
      const v = ++version.current;
      requested.current = target;
      const message: LayoutWorkerRequest = { kind: "flow", version: v, flow: target };
      if (worker.current) worker.current.postMessage(message);
      else onMainThread(target, v);
    };

    if (typeof Worker !== "undefined") {
      const w = new Worker(new URL("../../workers/layout.worker.ts", import.meta.url), { type: "module" });
      w.onmessage = (e: MessageEvent<FlowLayoutResponse>) => {
        const m = e.data;
        if (m.kind !== "flow" || m.version !== version.current) return; // stale
        const target = requested.current;
        setAnswer("error" in m ? { flow: target, geometry: null, error: m.error } : { flow: target, geometry: m.geometry, error: null });
      };
      w.onerror = (e) => {
        // The worker could not start. Slower, but the diagram still appears.
        e.preventDefault();
        console.warn("The layout worker failed, so the flow is laid out on the main thread:", e.message);
        w.terminate();
        worker.current = null;
        if (requested.current) send.current(requested.current);
      };
      worker.current = w;
    }
    if (requested.current) send.current(requested.current);
    return () => {
      worker.current?.terminate();
      worker.current = null;
      send.current = () => {};
    };
  }, []);

  useEffect(() => {
    if (flow) send.current(flow);
    else requested.current = null;
  }, [flow]);

  return {
    geometry: answer.geometry,
    pending: !!flow && answer.flow !== flow,
    error: flow && answer.flow === flow ? answer.error : null,
  };
}
