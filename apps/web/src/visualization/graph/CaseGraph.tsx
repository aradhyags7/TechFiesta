/** Draws a case graph with G6, or with the SVG preview if G6 cannot run. */
import { lazy, Suspense, useCallback, useState } from "react";
import { LoadingState, ProvenanceBadge } from "@/components/feedback/Provenance";
import type { CaseGraphProps } from "./G6CaseGraph";
import { PreviewGraph } from "./PreviewGraph";

const G6CaseGraph = lazy(() => import("./G6CaseGraph"));

const hasCanvas = () => document.createElement("canvas").getContext("2d") !== null;

export function CaseGraph(props: CaseGraphProps) {
  const [works, setWorks] = useState(hasCanvas);
  const onFail = useCallback(() => setWorks(false), []);
  if (!works) {
    return (
      <div className="relative h-full" data-testid="svg-fallback">
        <PreviewGraph graph={props.graph} mode={props.mode} label={props.label} pulseEdgeIds={props.highlight?.transactions} marks={props.marks} tone={props.tone} />
        <div className="absolute top-3 right-3">
          <ProvenanceBadge kind="incomplete">Simplified view: parallel transfers overlap, use the table</ProvenanceBadge>
        </div>
      </div>
    );
  }
  return (
    <Suspense fallback={<LoadingState label="Loading graph…" />}>
      <G6CaseGraph {...props} onFail={onFail} />
    </Suspense>
  );
}
