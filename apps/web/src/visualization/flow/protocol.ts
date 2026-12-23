/** Messages between the flow view and the layout worker. Each request has a version; only the newest one's answer is used. */
import type { FlowGeometry } from "./flowLayout";
import type { TimeExpandedFlow } from "./timeExpanded";

export interface FlowLayoutRequest {
  kind: "flow";
  version: number;
  flow: TimeExpandedFlow;
}

export type FlowLayoutResponse =
  | { kind: "flow"; version: number; geometry: FlowGeometry }
  | { kind: "flow"; version: number; error: string };
