import { useSyncExternalStore } from "react";
import type { DataSource, SourceMode } from "./source";
import { mockSource } from "./mockSource";
import { createGeneratedSource, parseFixtureSize } from "@/mocks/generatedSource";
import { createClustersSource, isClustersFixture } from "@/mocks/clustersSource";

/**
 * Active data source: the synthetic fixture by default, so the demo needs no
 * server. The top bar's switch (api/switchSource.ts) moves to the live API.
 * Keep this the only place that holds the choice.
 */
// VITE_FIXTURE=synthetic-5000 swaps in a generated network for performance runs,
// VITE_FIXTURE=synthetic-clusters the 250-account candidate-ring fixture.
const fixture = import.meta.env.VITE_FIXTURE as string | undefined;
const size = parseFixtureSize(fixture);
export const fixtureSource: DataSource = isClustersFixture(fixture) ? createClustersSource() : size ? createGeneratedSource(size) : mockSource;
let active: DataSource = fixtureSource;
const listeners = new Set<() => void>();

export const getSource = (): DataSource => active;
export const setSource = (source: DataSource) => {
  active = source;
  listeners.forEach((l) => l());
};

const subscribe = (l: () => void) => {
  listeners.add(l);
  return () => {
    listeners.delete(l);
  };
};

/** Re-renders when the source changes. */
export const useSourceMode = (): SourceMode => useSyncExternalStore(subscribe, () => active.mode);
export const useSourceLabel = (): string => useSyncExternalStore(subscribe, () => active.label);
