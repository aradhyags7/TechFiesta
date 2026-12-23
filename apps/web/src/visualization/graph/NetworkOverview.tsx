/**
 * Picks the overview renderer: cosmos.gl with the money-movement layer when
 * WebGL2 works, otherwise the SVG preview. Both read the same GraphVM and store.
 */
import { lazy, Suspense, useCallback, useRef, useState } from "react";
import { LoadingState, ProvenanceBadge } from "@/components/feedback/Provenance";
import { useMediaQuery } from "@/hooks/useMediaQuery";
import type { EncodingMode } from "@/stores/investigation";
import type { Positions } from "@/visualization/layouts/useStableLayout";
import { hasWebGL2, type OverviewView } from "./overviewView";
import { PreviewGraph } from "./PreviewGraph";
import type { GraphVM } from "./viewModel";

const CosmosOverview = lazy(() => import("./CosmosOverview"));
const MoneyFlowLayer = lazy(() => import("@/visualization/simulation/MoneyFlowLayer").then((m) => ({ default: m.MoneyFlowLayer })));

/** The SVG layout runs on the main thread, so it stops being usable above this size. */
const SVG_LIMIT = 300;

interface Props {
  graph: GraphVM;
  /** From useStableLayout. Held by the view so it outlives this component. */
  positions: Positions;
  mode: EncodingMode;
  pulseEdgeIds?: Set<string>;
}

export function NetworkOverview({ graph, positions, mode, pulseEdgeIds }: Props) {
  const [webgl, setWebgl] = useState(hasWebGL2);
  const reducedMotion = useMediaQuery("(prefers-reduced-motion: reduce)");
  const view = useRef<OverviewView | null>(null);
  const onFail = useCallback(() => setWebgl(false), []);

  if (!webgl) {
    return (
      <div className="relative h-full" data-testid="svg-fallback">
        {graph.nodes.length <= SVG_LIMIT ? (
          <PreviewGraph graph={graph} mode={mode} pulseEdgeIds={pulseEdgeIds} />
        ) : (
          <p className="p-4 text-sm text-fg-muted">
            This graph has {graph.nodes.length} accounts, which is too many to draw without WebGL2. Use the list view instead.
          </p>
        )}
        <div className="absolute top-3 right-3">
          <ProvenanceBadge kind="incomplete">Simplified view: WebGL2 unavailable</ProvenanceBadge>
        </div>
      </div>
    );
  }
  return (
    <Suspense fallback={<LoadingState label="Loading graph…" />}>
      <div className="relative h-full">
        <CosmosOverview graph={graph} positions={positions} mode={mode} pulseEdgeIds={pulseEdgeIds} view={view} onFail={onFail} />
        {!reducedMotion && <MoneyFlowLayer view={view} />}
      </div>
    </Suspense>
  );
}
