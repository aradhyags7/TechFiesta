import type { DataSource } from "./source";
import { mockSource } from "./mockSource";
import { createGeneratedSource, parseFixtureSize } from "@/mocks/generatedSource";

/**
 * Active data source. Swap to the HTTP source once the API is published.
 * Keep this the only place that decides fixture vs live.
 */
// VITE_FIXTURE=synthetic-5000 swaps in a generated network for performance runs.
const size = parseFixtureSize(import.meta.env.VITE_FIXTURE as string | undefined);
let active: DataSource = size ? createGeneratedSource(size) : mockSource;

export const getSource = (): DataSource => active;
export const setSource = (source: DataSource) => {
  active = source;
};
