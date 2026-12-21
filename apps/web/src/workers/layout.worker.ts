import { layoutNewNodes, type LayoutRequest } from "@/visualization/layouts/stableLayout";

self.onmessage = (e: MessageEvent<LayoutRequest>) => {
  const positions = layoutNewNodes(e.data);
  self.postMessage(positions, { transfer: [positions.buffer] });
};
