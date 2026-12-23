/**
 * Layout off the main thread. Two kinds of request:
 * - "force": new account positions for the overview graph, answered in order.
 * - "flow": the AFCE flow diagram. Each request has a version, and an answer is
 *   sent only for the newest one: a request that a newer one has overtaken is
 *   skipped, or its answer dropped.
 */
import { layoutNewNodes, type LayoutRequest } from "@/visualization/layouts/stableLayout";
import type { FlowLayoutRequest, FlowLayoutResponse } from "@/visualization/flow/protocol";

export type LayoutWorkerRequest = { kind: "force"; request: LayoutRequest } | FlowLayoutRequest;
export type ForceLayoutResponse = { kind: "force"; positions: Float32Array };

let newestFlow = 0;

// A listener, not `onmessage`: ELK sets its own `self.onmessage` when it loads in a worker.
self.addEventListener("message", (e: MessageEvent<LayoutWorkerRequest>) => {
  const message = e.data;
  if (message.kind === "force") {
    const positions = layoutNewNodes(message.request);
    const answer: ForceLayoutResponse = { kind: "force", positions };
    self.postMessage(answer, { transfer: [positions.buffer] });
    return;
  }
  void layoutFlowFor(message);
});

async function layoutFlowFor({ version, flow }: FlowLayoutRequest) {
  newestFlow = Math.max(newestFlow, version);
  const send = (answer: FlowLayoutResponse) => version === newestFlow && self.postMessage(answer);
  try {
    const { layoutFlow } = await import("@/visualization/flow/flowLayout");
    self.onmessage = null; // ELK's handler would answer our messages too
    if (version !== newestFlow) return;
    send({ kind: "flow", version, geometry: await layoutFlow(flow) });
  } catch (error) {
    send({ kind: "flow", version, error: error instanceof Error ? error.message : String(error) });
  }
}
